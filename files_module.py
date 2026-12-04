from input import FileData, FilesInputContext


class FilesManager:
    """Disco de alocação contígua.
    Cada bloco guarda o nome do arquivo ou fica vazio. A busca de espaço é
    first-fit, sempre a partir do bloco 0. Os arquivos que já vêm na entrada
    não têm dono: só um processo de tempo real pode apagá-los. Quem pode
    criar ou apagar é decidido fora deste módulo.
    """

    def __init__(self, ctx: FilesInputContext) -> None:
        """Monta o disco e grava os arquivos que já ocupam segmentos.
        Args:
            ctx: Blocos do disco e arquivos iniciais lidos da entrada.
        Atributos:
            total_blocks: Quantidade de blocos do disco.
        """
        if ctx.total_blocks < 0:
            raise ValueError("A quantidade de blocos do disco não pode ser negativa.")
        self.total_blocks = ctx.total_blocks
        self._blocks: list[str | None] = [None] * ctx.total_blocks
        self._owners: dict[str, int] = {}
        for file in ctx.files:
            self._place(file)

    def _place(self, file: FileData) -> None:
        """Grava um arquivo já existente nos blocos indicados pela entrada.
        Args:
            file: Nome, primeiro bloco e quantidade de blocos.
        Raises:
            ValueError: Se o segmento é inválido, repete um nome ou se sobrepõe.
        """
        if file.block_count < 1:
            raise ValueError(f"Arquivo {file.file_name} deve ocupar pelo menos um bloco.")
        end = file.first_block + file.block_count
        if file.first_block < 0 or end > self.total_blocks:
            raise ValueError(f"Arquivo {file.file_name} não cabe no disco.")
        if self.find(file.file_name) is not None:
            raise ValueError(f"Arquivo inicial {file.file_name} aparece mais de uma vez.")
        if any(self._blocks[index] is not None for index in range(file.first_block, end)):
            raise ValueError(f"Arquivo {file.file_name} sobrepõe outro arquivo no disco.")
        for index in range(file.first_block, end):
            self._blocks[index] = file.file_name

    def find(self, name: str) -> tuple[int, int] | None:
        """Localiza um arquivo no disco.
        Args:
            name: Nome do arquivo.
        Returns:
            O primeiro bloco e a quantidade de blocos, ou None se não existe.
        """
        first = None
        count = 0
        for index, block in enumerate(self._blocks):
            if block != name:
                continue
            if first is None:
                first = index
            count += 1
        if first is None:
            return None
        return first, count

    def owner(self, name: str) -> int | None:
        """Devolve o processo que criou o arquivo durante a simulação.
        Arquivo que já veio na entrada e arquivo inexistente devolvem None.
        Quem for deletar distingue os dois casos com find.
        Args:
            name: Nome do arquivo.
        Returns:
            O pid do criador, ou None.
        """
        return self._owners.get(name)

    def map(self) -> str:
        """Monta o mapa de ocupação do disco.
        Returns:
            Um nome por bloco, com 0 no bloco vazio, separados por espaço.
        """
        labels: list[str] = []
        for block in self._blocks:
            if block is None:
                labels.append("0")
            else:
                labels.append(block)
        return " ".join(labels)

    def allocate(self, name: str, block_count: int, owner: int) -> int | None:
        """Reserva um trecho contíguo com first-fit, a partir do bloco 0.
        O arquivo entra inteiro no primeiro buraco que o comporta. Se o nome
        já existe ou o pedido não cabe, nada é gravado.
        Args:
            name: Nome do arquivo a criar.
            block_count: Quantidade de blocos pedida.
            owner: Pid do processo que está criando o arquivo.
        Returns:
            O primeiro bloco ocupado, ou None se não houver espaço.
        """
        if block_count < 1 or self.find(name) is not None:
            return None
        start = self._first_fit(block_count)
        if start is None:
            return None
        for index in range(start, start + block_count):
            self._blocks[index] = name
        self._owners[name] = owner
        return start

    def _first_fit(self, block_count: int) -> int | None:
        """Acha o primeiro trecho livre contíguo que comporta o pedido.
        A varredura começa no bloco 0 e para no primeiro buraco suficiente.
        Args:
            block_count: Quantidade de blocos pedida.
        Returns:
            O índice do primeiro bloco do trecho, ou None se não cabe.
        """
        run = 0
        run_start = 0
        for index, block in enumerate(self._blocks):
            if block is None:
                if run == 0:
                    run_start = index
                run += 1
                if run == block_count:
                    return run_start
            else:
                run = 0
        return None

    def delete(self, name: str) -> bool:
        """Libera todos os blocos do arquivo.
        Não verifica quem pediu a exclusão. Isso fica com quem chama.
        Args:
            name: Nome do arquivo a remover.
        Returns:
            True se o arquivo existia e foi removido, False se não existe.
        """
        found = self.find(name)
        if found is None:
            return False
        start, count = found
        for index in range(start, start + count):
            self._blocks[index] = None
        self._owners.pop(name, None)
        return True
