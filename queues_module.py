from collections import deque
from collections.abc import Callable

from constants import MAX_PRIORITY
from input import InputContext
from process_module import Process, ProcessState


class QueuesManager:
    QUANTUM = 1  # quantum de um ms ou uma unidade de tempo logico

    AGING_THRESHOLD = 20

    def __init__(
        self,
        ctx: InputContext,
        mem_allocate: Callable[[Process], bool],
        total_frames_check: Callable[[Process], bool],
    ) -> None:
        """Cria as filas de pronto, as filas de espera por memória e carrega os processos.

        Há 1 fila de pronto de tempo real e 3 de usuário, uma fila de espera
        por memória para cada área (tempo real e usuário) e uma fila dos
        processos que ainda não chegaram.

        Este módulo não conhece o gerenciador de memória. Ele usa apenas duas
        operações dele, recebidas como funções: uma que reserva os frames do
        processo e outra que diz se o pedido pode ser atendido algum dia. A
        liberação de frames fica com quem encerra o processo, não com as filas.

        Args:
            ctx: Dados lidos da entrada, de onde saem os processos.
            mem_allocate: Tenta reservar os frames do processo. Devolve True se
                reservou e False se faltou espaço agora.
            total_frames_check: Diz se o processo pode caber algum dia na área
                dele. Devolve False para pedidos que nunca serão atendidos.
        """
        self.real_time_queue: deque[int] = deque()
        self.user_queues: list[deque[int]] = [deque(), deque(), deque()]

        self.arrived_rt_queue: deque[int] = deque()
        self.arrived_user_queue: deque[int] = deque()

        self.pcb_table: dict[int, Process] = {}

        self.initializing_queue: deque[Process] = deque()

        self.load_processes(ctx)

        self.total_frames_check = total_frames_check
        self.mem_allocate = mem_allocate

    def get_process(self, pid: int) -> Process | None:
        """Consulta um processo na tabela central de processos.
        Args:
            pid: Identificador do processo.
        Returns:
            O processo, ou None se ele ainda não chegou ao sistema.
        """
        return self.pcb_table.get(pid)

    def load_processes(self, ctx: InputContext) -> None:
        """Cria Processos com base no arquivo passado
        Args:
            path: Caminho para arquivo com detalhes de cada processo
        """
        Process.reset_ids()
        processes = [Process(data) for data in ctx.processes]
        self.initializing_queue.extend(sorted(processes, key=lambda p: p.start_time))


    def tick(self, current_tick: int):
        """Interface padrão dos elementos que dependem do tempo lógico
        Args:
            current_tick: tick atual da simulação
        """
        self.update_queues(current_tick)

    def update_queues(self, current_tick: int) -> None:
        """Verifica processos que chegaram agora e ajusta prioridade com idade.
        Args:
            current_tick: tick atual da simulação
        """
        self._update_initialization(current_tick)
        self._update_arrived(current_tick, self.arrived_rt_queue)
        self._update_arrived(current_tick, self.arrived_user_queue)
        self._age_waiting_processes(current_tick)

    def _update_initialization(self, current_tick: int):
        """Move para a fila de espera por memória os processos que chegaram agora.
        O processo entra na tabela central e vai para a fila da área dele:
        tempo real se a prioridade for 0, usuário nos demais casos.
        Args:
            current_tick: tick atual da simulação
        """
        while (
            self.initializing_queue
            and self.initializing_queue[0].start_time == current_tick
        ):
            p = self.initializing_queue.popleft();
            self.pcb_table[p.pid] = p
            if(p.priority == 0):
                self.arrived_rt_queue.append(p.pid)
            else:
                self.arrived_user_queue.append(p.pid)

    def _update_arrived(self, current_tick: int, queue: deque[int]) -> None:
        """Admite, em ordem de chegada, os processos de uma fila de espera por memória.
        Olha a cabeça da fila sem removê-la. Se o processo nunca vai caber na
        área dele, remove, avisa e o marca como terminado. Se a reserva de
        frames der certo, remove, marca como pronto e o encaminha às filas de
        pronto. Se faltar espaço agora, para sem remover, para que ninguém passe
        na frente dele. A cabeça é tentada de novo no tick seguinte, depois que
        algum processo devolver frames.
        Args:
            current_tick: tick atual da simulação
            queue: Fila de espera de uma das áreas (tempo real ou usuário).
        """
        while queue:
            p = self.pcb_table[queue[0]]
            if self.total_frames_check(p):
                can_allocate = self.mem_allocate(p)
                if can_allocate:
                    p = self.pcb_table[queue.popleft()]
                    p.state = ProcessState.Ready
                    self._route(p, current_tick)
                else:
                    break
            else:
                #TODO: decidir o que fazer com processos que pedem mais frames do que existem
                p = self.pcb_table[queue.popleft()]
                print(f"Processo P{p.pid} pede mais espaço de memória do que o permitido ou tenta alocar 0 frames.")
                p.state = ProcessState.Finished

    def _age_waiting_processes(self, current_tick: int) -> None:
        """Verifica idade de cada processo para verificar se ele pode subir de prioridade
        Args:
            current_tick: tick atual da simulação
        """
        for i in range(1, MAX_PRIORITY):
            aged = []
            for pid in self.user_queues[i]:
                p = self.pcb_table[pid]
                if current_tick - p.waiting_since > QueuesManager.AGING_THRESHOLD:
                    aged.append(pid)

            for pid in aged:
                self.user_queues[i].remove(pid)
                p = self.pcb_table[pid]
                p.priority -= 1
                self._route(p, current_tick)

    def _route(self, process: Process, current_tick: int) -> None:
        """Roteia o processo para a fila final correta
        Args:
            process: processo que deve ser roteado
            current_tick: tick atual da simulação
        """
        process.waiting_since = current_tick

        if process.priority == 0:
            self.real_time_queue.append(process.pid)
        else:
            self.user_queues[process.priority - 1].append(process.pid)

    def next_process(self) -> Process | None:
        """Retira o próximo processo a ser despachado.
        A fila de tempo real tem preferência. Entre as de usuário vale a de
        maior prioridade que tiver alguém, e dentro de cada fila a ordem é FIFO.
        Returns:
            O processo retirado da fila, ou None se não há nenhum pronto.
        """
        if self.real_time_queue:
            return self.pcb_table[self.real_time_queue.popleft()]

        for queue in self.user_queues:
            if queue:
                return self.pcb_table[queue.popleft()]

        return None

    def requeue(self, process: Process, current_tick: int) -> None:
        """Rebaixa um processo de usuário que esgotou o quantum e o devolve às filas.
        A prioridade aumenta em um nível, sem passar de MAX_PRIORITY.
        Args:
            process: Processo que acabou de usar o quantum.
            current_tick: tick atual da simulação
        """
        process.priority = min(process.priority + 1, MAX_PRIORITY)
        self._route(process, current_tick)

    def is_finished(self) -> bool:
        """Verifica se não resta processo para chegar, esperar memória ou rodar.
        Returns:
            True se as filas de chegada, de espera por memória e de pronto
            estão todas vazias.
        """
        return (
            not self.initializing_queue
            and not self.arrived_rt_queue
            and not self.arrived_user_queue
            and not self.real_time_queue
            and all(not queue for queue in self.user_queues)
        )

    def unblock(self, pid: int, current_tick: int) -> None:
        """Devolve às filas de pronto um processo que estava bloqueado por E/S.
        Args:
            pid: Processo acordado pela liberação de recursos.
            current_tick: tick atual da simulação
        """
        process = self.pcb_table[pid]
        process.state = ProcessState.Ready
        self._route(process, current_tick)