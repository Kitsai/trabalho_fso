from enum import Enum
from process_module import Process
from sync import Semaphore

class Resource(Enum):
    PRINTER = 0
    SCANNER = 1
    MODEM = 2
    SATA = 3

RESOURCE_CAPACITY = {
    Resource.PRINTER: 2,
    Resource.SCANNER: 1,
    Resource.MODEM: 1,
    Resource.SATA: 2,
}

class IoManager:
    """Gerencia o uso exclusivo dos recursos de E/S.
    A alocação é tudo ou nada: um processo recebe todos os recursos que pediu
    ou nenhum. Quem espera não segura recursos, o que impede deadlock.
    """
    def __init__(self):
        """Cria os semáforos e os registros de posse e de pedidos pendentes.
        Atributos:
            _semaphores: Um semáforo por recurso, que conta as unidades livres.
            _sync: Semáforo iniciado em 0, cuja fila guarda os processos
                bloqueados em ordem de chegada.
            _held_resources: Recursos em posse de cada pid.
            _pending_requests: Recursos que cada pid bloqueado está esperando.
        """
        self._semaphores = {resource: Semaphore(capacity) for resource, capacity in RESOURCE_CAPACITY.items()}
        self._sync = Semaphore(0)
        self._held_resources : dict[int, set[Resource]] = {}
        self._pending_requests: dict[int, list[Resource]] = {}

    def _requested_resources(self, process: Process) -> list[Resource]:
        """Lista os recursos que o processo pede.
        Args:
            process: Processo cujas requisições serão consultadas.
        Returns:
            Recursos pedidos, sempre na ordem em que aparecem em Resource.
        """
        requests = [
            (Resource.PRINTER, process.printer_req),
            (Resource.SCANNER, process.scanner_req),
            (Resource.MODEM, process.modem_req),
            (Resource.SATA, process.sata_req)
        ]
        return [resource for resource, is_req in requests if is_req]

    def _fits(self, resources: list[Resource]) -> bool:
        """Verifica se há unidade livre de todos os recursos, sem pegá-los.
        Args:
            resources: Recursos pedidos, sem repetição.
        Returns:
            True se todos têm ao menos uma unidade livre (ou se a lista é
            vazia), False caso contrário.
        """
        for resource in resources:
            if self._semaphores[resource].value() == 0:
                return False
        return True

    def _take_all(self, pid: int, resources: list[Resource]) -> None:
        """Pega uma unidade de cada recurso e registra a posse do processo.
        Deve ser chamado somente depois que _fits aprovar a mesma lista, pois
        o resultado de cada try_down não é conferido.
        Args:
            pid: Processo que passa a ser dono das unidades.
            resources: Recursos a serem pegos.
        """
        pid_resources = self._held_resources.setdefault(pid, set())

        for resource in resources:
            self._semaphores[resource].try_down()
            pid_resources.add(resource)

    def allocate(self, process: Process) -> bool:
        """Tenta alocar, de uma só vez, todos os recursos que o processo pede.

        Processos de tempo real, processos sem pedidos e processos que já têm
        a posse (acordados por release) são aprovados sem pegar nada novo. Os
        demais só recebem os recursos se não houver ninguém esperando e se
        todos estiverem livres. Caso contrário, não pegam nenhum e entram no
        fim da fila de bloqueio.
        Args:
            process: Processo que está sendo despachado.
        Returns:
            True se o processo pode executar, False se ficou bloqueado.
        """
        if process.priority == 0:
            return True

        if process.pid in self._held_resources:
            return True
        
        requested = self._requested_resources(process)

        if not requested:
            return True

        if self._sync.first_waiting() is None and self._fits(requested):
            self._take_all(process.pid, requested)
            return True

        self._pending_requests[process.pid] = requested
        self._sync.down(process.pid)
        return False

    def release(self, process:Process) -> list[int]:
        """Libera os recursos de um processo terminado e atende a fila.

        Os processos bloqueados são atendidos em ordem de chegada. Cada um
        recebe todos os seus recursos antes de ser acordado. O atendimento
        para no primeiro pedido que não couber, para que ninguém passe na
        frente dele e ele não sofra starvation.
        Args:
            process: Processo que terminou a execução.
        Returns:
            Pids acordados, em ordem de atendimento. A lista é vazia se
            nenhum pôde ser atendido. Quem chama deve devolvê-los às filas
            de pronto.
        """
        awake_list = []
        released_resources = self._held_resources.pop(process.pid, set())
        
        for resource in released_resources:
            self._semaphores[resource].up()

        while True:
            next_pid = self._sync.first_waiting()
            if next_pid is None:
                break
            next_request = self._pending_requests[next_pid]
            if not self._fits(next_request):
                break
            
            self._pending_requests.pop(next_pid)
            self._take_all(next_pid, next_request)
            self._sync.up()
            awake_list.append(next_pid)
        
        return awake_list