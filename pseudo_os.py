import sys
from collections import deque

from files_module import FilesManager
from input import FileOperationData, read_input
from memory_module import MemoryManager
from process_module import Process, ProcessState
from queues_module import QueuesManager
from resources_module import IoManager


class PseudoOs:
    def __init__(self, processes: str, operations: str, strings: str):
        """Lê a entrada e cria os gerenciadores do pseudo-SO.
        O gerenciador de memória é criado antes das filas porque estas recebem
        dele as duas perguntas usadas na admissão.
        Args:
            processes: Caminho do arquivo com os dados dos processos.
            operations: Caminho do arquivo com as operações de arquivo.
            strings: Caminho do arquivo com as strings de referência de páginas.
        Atributos:
            page_faults: Faltas de página de cada pid, preenchido ao terminar.
            clock: Tick lógico atual, que avança uma unidade por iteração.
        """
        self.context = read_input(processes, operations, strings)
        self.memory = MemoryManager()
        self.queues = QueuesManager(
            self.context, self.memory.allocate, self.memory.total_frames_check
        )
        self.files = FilesManager(self.context.files_ctx)
        self.io = IoManager()

        self.page_faults: dict[int, int] = {}
        self.clock = 0
        self.file_operations: dict[int, deque[tuple[int, FileOperationData]]] = {}
        for number, operation in enumerate(self.context.files_ctx.operations, 1):
            self.file_operations.setdefault(operation.process_id, deque()).append(
                (number, operation)
            )
        self.file_results: list[str] = []

    def run(self) -> None:
        """Executa a simulação até que todos os processos tenham terminado.
        A cada tick as filas admitem processos e envelhecem os que esperam. Se
        não há processo em execução, o despachante escolhe o próximo que
        consiga seus recursos de E/S. Em seguida roda uma instrução do processo
        corrente. Ao terminar ele é encerrado, e um de usuário que esgota o
        quantum é rebaixado e devolvido às filas, enquanto o de tempo real
        continua até acabar. No fim imprime o resumo de faltas de página.
        """

        ## simulação escalonamento + gerenciamento de recursos + limite de memoria.

        current_process: Process | None = None

        while current_process is not None or not self.queues.is_finished():
            self.queues.tick(self.clock)

            while current_process is None:
                candidate = self.queues.next_process()
                if candidate is None:
                    break
                if self._can_dispatch(candidate):
                    current_process = candidate

            if current_process is not None:
                self._run_file_operation(current_process)
                finished = self._run_instruction(current_process)

                if finished:
                    self._finish(current_process)
                    current_process = None
                elif not current_process.is_real_time():
                    self.queues.requeue(current_process, self.clock)
                    current_process = None

            self.clock += 1

        self._fail_pending_file_operations()
        self._print_file_results()
        self._print_page_faults()

    def _run_file_operation(self, process: Process) -> None:
        """Executa a próxima operação do processo no seu tick de CPU."""
        pending = self.file_operations.get(process.pid)
        if pending:
            number, operation = pending.popleft()
            success, message = self._execute_file_operation(process, operation)
            self._record_file_result(number, success, message)

    def _fail_pending_file_operations(self) -> None:
        """Registra as operações que não tiveram oportunidade de executar."""
        pending = sorted(
            (number, pid) for pid, operations in self.file_operations.items()
            for number, _ in operations
        )
        for number, pid in pending:
            if pid < 0 or pid >= len(self.context.processes):
                message = f"O processo {pid} não existe."
            else:
                process = self.queues.get_process(pid)
                if process is not None and process.instructions_run >= process.process_time:
                    message = f"O processo {pid} terminou antes de executar esta operação."
                else:
                    message = f"O processo {pid} não completou sua execução."
            self._record_file_result(number, False, message)

    def _record_file_result(self, number: int, success: bool, message: str) -> None:
        status = "Sucesso" if success else "Falha"
        self.file_results.append(f"Operação {number} => {status}\n{message}")

    def _execute_file_operation(self, process: Process, operation: FileOperationData) -> tuple[bool, str]:
        """Cria ou remove um arquivo, respeitando a propriedade e a prioridade."""
        name = operation.file_name
        pid = process.pid
        if operation.op_code == 0:
            if self.files.find(name) is not None:
                return False, f"O arquivo {name} já existe."
            blocks = operation.create_blocks
            if blocks is None or blocks < 1:
                return False, f"Tamanho inválido para o arquivo {name}."
            start = self.files.allocate(name, blocks, pid)
            if start is None:
                return False, f"O processo {pid} não pode criar o arquivo {name} (falta de espaço contíguo)."
            indices = ", ".join(str(index) for index in range(start, start + blocks))
            return True, f"O processo {pid} criou o arquivo {name} (blocos {indices})."

        if self.files.find(name) is None:
            return False, f"O processo {pid} não pode deletar o arquivo {name} porque ele não existe."
        if not process.is_real_time() and self.files.owner(name) != pid:
            return False, f"O processo {pid} não tem permissão para deletar o arquivo {name}."
        self.files.delete(name)
        return True, f"O processo {pid} deletou o arquivo {name}."

    def _print_file_results(self) -> None:
        """Exibe os resultados registrados e o mapa final do disco."""
        print("\nSistema de arquivos =>")
        for result in self.file_results:
            print(result)
        print("Mapa de ocupação do disco:")
        print(self.files.map())

    def _can_dispatch(self, process: Process) -> bool:
        """Decide se o candidato pode ocupar a CPU agora.
        Um processo que já executou alguma instrução já tem seus recursos e
        segue direto. No primeiro despacho, os recursos de E/S são pedidos de
        uma vez: se algum faltar, o processo fica bloqueado e sai das filas de
        pronto até ser acordado. Se conseguir, a mensagem do despachante é
        exibida.
        Args:
            process: Processo retirado das filas de pronto.
        Returns:
            True se pode executar, False se ficou bloqueado.
        """
        if process.instructions_run > 0:
            return True
        if not self.io.allocate(process, self.clock):
            process.state = ProcessState.Blocked
            return False
        self._announce(process)
        return True

    def _announce(self, process: Process) -> None:
        """Exibe a mensagem do despachante quando o processo começa.
        Mostra pid, frames, prioridade, tempo e pedidos de E/S, e marca o
        processo como pronto.
        Args:
            process: Processo que está sendo despachado pela primeira vez.
        """
        print("dispatcher => ")
        print(f"    PID: {process.pid}")
        print(f"    frames: {process.workset_size}")
        print(f"    priority: {process.priority}")
        print(f"    time: {process.process_time}")
        print(f"    printers: {int(process.printer_req)}")
        print(f"    scanners: {int(process.scanner_req)}")
        print(f"    modems: {int(process.modem_req)}")
        print(f"    drives: {int(process.sata_req)}")
        print(f"process {process.pid} =>")
        print(f"[t={self.clock}] P{process.pid} STARTED")
        process.state = ProcessState.Ready

    def _run_instruction(self, process: Process) -> bool:
        """Executa uma instrução (um quantum) do processo.
        Args:
            process: Processo que está na CPU.
        Returns:
            True se o tempo restante chegou a zero, False caso contrário.
        """
        process.instructions_run += 1
        print(f"[t={self.clock}] P{process.pid} instruction {process.instructions_run} priority {process.priority}")

        process.remaining_time -= 1
        return process.remaining_time == 0

    def _finish(self, process: Process) -> None:
        """Encerra um processo, devolve o que ele usava e registra as faltas de página.
        Libera os recursos de E/S e devolve às filas de pronto os processos
        que passaram a conseguir os seus. Libera também os frames de memória,
        que serão usados na próxima admissão. Por fim calcula as faltas de
        página com a string de referência do processo.
        Args:
            process: Processo que terminou a execução.
        """
        print(f"[t={self.clock}] P{process.pid} return SIGINT")
        process.state = ProcessState.Finished
        awakes = self.io.release(process)
        for pid in awakes:
            self.queues.unblock(pid, self.clock)

        self.memory.release(process)
        self.page_faults[process.pid] = self.memory.count_page_faults(
            process, self._page_references(process)
        )

    def _page_references(self, process: Process) -> list[int]:
        """Devolve a string de referência associada ao pid do processo.
        As linhas do arquivo de páginas seguem a ordem em que os pids foram
        atribuídos, que é a ordem das linhas do arquivo de processos.
        Args:
            process: Processo que terminou a execução.
        Returns:
            Lista de páginas da string daquele pid.
        Raises:
            ValueError: Se o arquivo de páginas não tem linha para esse pid.
        """
        requests = self.context.page_requests
        if process.pid >= len(requests):
            raise ValueError(
                f"Não há string de referência para o processo P{process.pid}."
            )
        return requests[process.pid]

    def _print_page_faults(self) -> None:
        """Imprime o resumo de paginação depois da simulação dos processos.
        O texto segue o exemplo do enunciado e fica separado do log do
        despachante. Os processos aparecem em ordem de pid, e só entram os
        que chegaram a executar.
        """
        print()
        print("Número de Faltas de Páginas por processo:")
        for pid in sorted(self.page_faults):
            faults = self.page_faults[pid]
            print(f"P{pid} = {faults} faltas de páginas")


if __name__ == "__main__":
    argc = len(sys.argv) - 1

    if argc < 3:
        print("You need to pass 3 files on this order:")
        print(
            "python pseudo_os.py <process infos> <file operations> <page ref strings>"
        )
        sys.exit(1)

    processes = sys.argv[1]
    operations = sys.argv[2]
    strings = sys.argv[3]

    os = PseudoOs(processes, operations, strings)

    os.run()
