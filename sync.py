from collections import deque
from dataclasses import dataclass


@dataclass
class Semaphore:
    """Semáforo de contagem para a simulação sequencial.
    Nada bloqueia de fato: quem não consegue uma unidade pode ter o pid
    guardado em uma fila FIFO, e cabe a quem chama tirá-lo da execução.
    """

    _count: int
    _block_queue: deque[int]

    def __init__(self, entries: int) -> None:
        """Cria o semáforo com a fila de bloqueio vazia.
        Args:
            entries: Valor inicial do contador. Em um semáforo de recurso é
                a quantidade de unidades; em um de sincronização é 0.
        """
        self._count = entries
        self._block_queue = deque[int]()

    def up(self) -> int | None:
        """Libera uma unidade ou a entrega a quem está esperando.
        Com alguém na fila, o primeiro é removido e passa a ser o dono da
        unidade, sem que o contador mude. Com a fila vazia, o contador sobe.
        Returns:
            O pid acordado, ou None se ninguém estava esperando. O pid 0 é
            válido, então o retorno deve ser comparado com None.
        """
        if self._block_queue:
            pid = self._block_queue.popleft()
            return pid

        self._count += 1
        return None

    def down(self, pid: int) -> bool:
        """Pega uma unidade ou coloca o processo na fila de bloqueio.
        Args:
            pid: Processo que pede a unidade.
        Returns:
            True se conseguiu a unidade. False se o pid entrou na fila.
        """
        if self._count > 0:
            self._count -= 1
            return True
        self._block_queue.append(pid)

        return False

    def try_down(self) -> bool:
        """Pega uma unidade somente se houver alguma livre, sem enfileirar.
        Returns:
            True se conseguiu a unidade, False caso contrário.
        """
        if self._count > 0:
            self._count -= 1
            return True
        return False

    def value(self) -> int:
        """Consulta o contador sem alterá-lo.
        Returns:
            Quantidade de unidades livres.
        """
        return self._count

    def first_waiting(self) -> int | None:
        """Consulta o primeiro da fila de bloqueio sem removê-lo.
        Returns:
            O pid do primeiro da fila, ou None se a fila estiver vazia.
        """
        if self._block_queue:
            return self._block_queue[0]
        return None

    def remove(self, pid: int) -> None:
        """Tira um pid específico da fila de bloqueio, em qualquer posição.
        Usado para acordar um processo que não está no começo da fila, sem
        mexer no contador.
        Args:
            pid: Processo a ser removido da fila.
        Raises:
            ValueError: Se o pid não estiver na fila.
        """
        return self._block_queue.remove(pid)
