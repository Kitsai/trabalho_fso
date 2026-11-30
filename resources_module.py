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
    def __init__(self):
        self._semaphores = {resource: Semaphore(capacity) for resource, capacity in RESOURCE_CAPACITY.items()}
        self._held_resources : dict[int, set[Resource]] = {}

    def _requested_resources(self, process: Process) -> list[Resource]:
        requests = [
            (Resource.PRINTER, process.printer_req),
            (Resource.SCANNER, process.scanner_req),
            (Resource.MODEM, process.modem_req),
            (Resource.SATA, process.sata_req)
        ]
        return [resource for resource, is_req in requests if is_req]

    def allocate(self, process: Process) -> bool:
        """
        Tenta alocar recursos pedidos pelo processo.
        Args:
            Process: Processo que tenta alocar dispositivos
        Returns:
            Bool: Indica se conseguiu alocar ou nao
        """
        if process.priority == 0:
            return True

        held = self._held_resources.setdefault(process.pid, set())

        for resource in self._requested_resources(process):
            if resource not in held:
                acquired = self._semaphores[resource].down(process.pid)
                if not acquired:
                    return False
                held.add(resource)
        return True

    def release(self, process:Process) -> list[int]:
        """
        Libera recurso usado por processo.
        Args:
            Processo: precisa liberar dispositivos
        Returns:
            Lista de ints: representa PIDs que recebem recursos
        """
        popped_resources = self._held_resources.pop(process.pid, set())

        for resource in sorted(popped_resources, key=lambda item: item.value):
            self._semaphores[resource].up()
        return []