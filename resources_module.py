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
        self._semaphores = {
            resource: Semaphore(capacity)
            for resource, capacity in RESOURCE_CAPACITY.items()
        }
        self._sync = Semaphore(0)
        self._held_resources: dict[int, set[Resource]] = {}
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
            (Resource.SATA, process.sata_req),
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

    def _conflicting(self, request: list[Resource], reserved: set[Resource]) -> bool:
        """Verifica se o pedido divide algum recurso com os reservados.
        Args:
            request: Recursos pedidos pelo processo.
            reserved: Recursos reservados por processos que estão esperando.
        Returns:
            True se ao menos um recurso do pedido está entre os reservados,
            False se o pedido não tem nenhum recurso em comum com eles.
        """
        return not reserved.isdisjoint(request)

    def _pending_resources(self) -> set[Resource]:
        """Reúne os recursos pedidos por todos os processos bloqueados.
        Returns:
            Conjunto com a união dos pedidos pendentes, vazio se ninguém
            está esperando.
        """
        return {
            resource
            for resource_list in self._pending_requests.values()
            for resource in resource_list
        }

    def allocate(self, process: Process, current_tick: int) -> bool:
        """Tenta alocar, de uma só vez, todos os recursos que o processo pede.

        Processos de tempo real, processos sem pedidos e processos que já têm
        a posse (acordados por release) são aprovados sem pegar nada novo. Os
        demais só recebem os recursos se todos estiverem livres e se o pedido
        não dividir nenhum recurso com um processo que já espera, para que
        ninguém ultrapasse quem chegou antes e precisa do mesmo recurso. Quem
        não divide recurso com a fila pode passar. Caso contrário, o processo
        não pega nenhum e entra no fim da fila de bloqueio.
        Args:
            process: Processo que está sendo despachado.
        Returns:
            True se o processo pode executar, False se ficou bloqueado.
        """
        if process.is_real_time():
            return True

        if process.pid in self._held_resources:
            return True

        requested = self._requested_resources(process)

        if not requested:
            return True

        if self._fits(requested) and not self._conflicting(
            requested, self._pending_resources()
        ):
            self._take_all(process.pid, requested)
            return True

        self._pending_requests[process.pid] = requested
        self._sync.down(process.pid)
        print(f"[t={current_tick}] P{process.pid} blocked waiting io resources")
        return False

    def release(self, process: Process) -> list[int]:
        """Libera os recursos de um processo terminado e atende a fila.

        Percorre os bloqueados uma vez, em ordem de chegada. Um bloqueado é
        atendido se todos os seus recursos estão livres e se o pedido não
        divide recurso com nenhum bloqueado anterior que continuou esperando.
        Quem continua esperando reserva os recursos que pediu, para que os
        processos de trás não passem na frente dele e ele não sofra
        starvation. Cada atendido recebe todos os seus recursos antes de ser
        acordado.
        Args:
            process: Processo que terminou a execução.
        Returns:
            Pids acordados, em ordem de atendimento. A lista é vazia se
            nenhum pôde ser atendido. Quem chama deve devolvê-los às filas
            de pronto.
        """
        released_resources = self._held_resources.pop(process.pid, set())

        for resource in released_resources:
            self._semaphores[resource].up()

        awake_list = []
        reserved = set[Resource]()

        for pid in list(self._pending_requests):
            request = self._pending_requests[pid]

            conflict = self._conflicting(request, reserved)

            if self._fits(request) and not conflict:
                self._pending_requests.pop(pid)
                self._take_all(pid, request)
                self._sync.remove(pid)
                awake_list.append(pid)
            else:
                for res in request:
                    reserved.add(res)
        return awake_list
