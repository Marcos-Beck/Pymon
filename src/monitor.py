import argparse # recebe configuracoes e parametros pelo terminal
import fnmatch # compara nomes de arquivos com padroes
import os 
import sys # obtem informacoes do py que esta rodando
import subprocess 
import threading # executa funcoes em paralelo
import time
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

try:
    from .modules import terminal
except ImportError:
    from .modules import terminal

# configuracoes

PASTAS_IGNORADAS = {
    '.git',
    '__pycache__',
    '.venv',
    'env',
    'venv',
    'build',
    'dist',
    '.pytest_cache'
}

MARCADORES_RAIZ = (
    '.git',
    'pyproject.toml',
    'setup.py',
    'setup.cfg',
    'requirements.txt',
)

processo = None # armazenar o processo do py que esta rodando

bloqueio_processo = threading.Lock() # impede que o processo seja reiniciado enquanto ele esta rodando

bloqueio_timer = threading.Lock() # impede que o temporizador seja reiniciado enquanto ele esta rodando

timer_reinicio = None # temporizador para guardar o tempo de espera antes de reiniciar o processo

encerrando = threading.Event() # sinaliza que o processo esta sendo encerrado

# FUNCOES AUX 

def encontrar_raiz_projeto(inicio=None):
    '''
    Procura a raiz do projeto subindo na árvore de diretórios a partir de `inicio`
    (ou do diretório atual). Se não encontrar marcadores, retorna `inicio`.
    '''
    atual = Path(inicio).resolve() if inicio else Path.cwd().resolve()

    if atual.is_file():
        atual = atual.parent

    for pasta in (atual, *atual.parents):
        if any((pasta / marcador).exists() for marcador in MARCADORES_RAIZ):
            return pasta

    return atual

def carregar_ignorados(raiz):
    '''
    Carrega os arquivos e pastas ignorados do arquivo .pymonignore na raiz do projeto.
    '''
    ignorados = []

    arquivo_ignore = raiz / '.pymonignore'

    if not arquivo_ignore.exists():
        return []

    return [
        linha.strip()
        for linha in arquivo_ignore.read_text(encoding='utf-8').splitlines()
        if linha.strip()
    ]

def salvar_ignorados(raiz, padroes):
    '''
    Salva as regras de ignorados no arquivo .pymonignore.
    '''
    arquivo = raiz / '.pymonignore'

    conteudo = '\n'.join(padroes)

    arquivo.write_text(
        conteudo + ('\n' if conteudo else ''),
        encoding='utf-8'
    )

def _corresponde_padrao(relativo_lower, nome_lower, partes, padrao):
    padrao = padrao.strip().replace('\\', '/').strip('/').lower()

    if not padrao:
        return False

    if '/' in padrao:
        return (
            relativo_lower == padrao
            or relativo_lower.startswith(padrao + '/')
            or fnmatch.fnmatch(relativo_lower, padrao)
        )

    if fnmatch.fnmatch(nome_lower, padrao):
        return True

    if fnmatch.fnmatch(relativo_lower, padrao):
        return True

    return any(fnmatch.fnmatch(parte, padrao) for parte in partes)


def caminho_ignorado(caminho, raiz, padroes, excecoes=None):
    '''
    Verifica se o caminho deve ser ignorado.
    '''
    caminho = Path(caminho)
    excecoes = excecoes or []

    try:
        relativo = caminho.resolve().relative_to(raiz.resolve()).as_posix()
    except ValueError:
        relativo = caminho.resolve().as_posix()

    relativo_lower = relativo.lower()
    nome_lower = caminho.name.lower()
    partes = relativo_lower.split('/')

    # verifica excecoes (tem prioridade sobre regras de ignorar e pastas padrao)
    for padrao in excecoes:
        if _corresponde_padrao(relativo_lower, nome_lower, partes, padrao):
            return False

    # ignora arquivo de configuracao do proprio monitor
    if nome_lower == '.pymonignore':
        return True

    # ignora pastas padrao
    if any(parte in PASTAS_IGNORADAS for parte in partes):
        return True

    # verifica padroes adicionais de ignorar
    for padrao in padroes:
        if _corresponde_padrao(relativo_lower, nome_lower, partes, padrao):
            return True

    return False

# SELECAO DO ARQUIVO

def listar_arquivos(raiz, padroes=None, excecoes=None, apenas_py=True):
    '''
    Lista todos os arquivos .py na raiz e subpastas, ignorando pastas e arquivos especificados.
    '''
    arquivos = []
    padroes = padroes or []
    excecoes = excecoes or []

    for pasta, subpastas, nomes in os.walk(raiz):

        # evita entrar em pastas ignoradas quando nao ha excecoes (--unignore)
        if not excecoes:
            subpastas[:] = [
                nome for nome in subpastas
                if not caminho_ignorado(Path(pasta) / nome, raiz, padroes, excecoes)
            ]

        for nome in nomes:

            if apenas_py and not nome.lower().endswith('.py'):
                continue

            caminho = Path(pasta) / nome

            if not caminho_ignorado(caminho, raiz, padroes, excecoes):
                arquivos.append(caminho)

    return sorted(arquivos)

def listar_arquivos_ignorados(raiz, padroes=None, excecoes=None, apenas_py=True):
    '''
    Lista os arquivos ignorados pelas regras de --ignore (desconsiderando PASTAS_IGNORADAS).
    '''
    ignorados = []
    padroes = padroes or []
    excecoes = excecoes or []

    if not padroes:
        return ignorados

    for pasta, subpastas, nomes in os.walk(raiz):
        subpastas[:] = [
            nome for nome in subpastas
            if nome.lower() not in PASTAS_IGNORADAS
        ]

        for nome in nomes:
            if apenas_py and not nome.lower().endswith('.py'):
                continue
            caminho_arquivo = Path(pasta) / nome
            if caminho_ignorado(caminho_arquivo, raiz, padroes, excecoes):
                ignorados.append(caminho_arquivo)

    return sorted(ignorados)

def selecionar_arquivo(raiz, informado=None, padroes=None, excecoes=None):
    '''
    Seleciona o arquivo .py a ser executado.
    '''
    # caso informado pelo comando
    if informado:

        arquivo = Path(informado)

        if not arquivo.is_absolute():
            candidato_cwd = (Path.cwd() / arquivo).resolve()
            arquivo = candidato_cwd if candidato_cwd.exists() else (raiz / arquivo).resolve()
        else:
            arquivo = arquivo.resolve()

    else:

        arquivos = listar_arquivos(raiz, padroes=padroes, excecoes=excecoes)

        if not arquivos:
            raise FileNotFoundError(
                'Nenhum arquivo .py encontrado na raiz e subpastas.'
            )
        terminal.etapa('Arquivos disponíveis:')

        for indice, arquivo in enumerate(arquivos, start=1):

            try: 
                nome = arquivo.relative_to(raiz)
            except ValueError:
                nome = arquivo

            terminal.info(f'[{indice}] {nome}')

        while True:

            escolha = input('\nSelecione o arquivo: ').strip()

            if escolha.isdigit():
                indice = int(escolha) - 1

                if 0 <= indice < len(arquivos):
                    arquivo = arquivos[indice]
                    break

                terminal.erro('Opção inválida.')

            else:

                arquivo = Path(escolha.strip('"').strip("'"))

                if not arquivo.is_absolute():
                    arquivo = raiz / arquivo

                arquivo = arquivo.resolve()

                if arquivo.is_file():
                    break

                terminal.erro('Arquivo não encontrado.')

    if not arquivo.exists():
        raise FileNotFoundError(
            f'Arquivo não encontrado: {arquivo}'
        )

    if not arquivo.is_file():
        raise ValueError(
            f'Caminho selecionado não é um arquivo: {arquivo}'
        )

    if arquivo.suffix.lower() != '.py':
        raise ValueError(
            f'Arquivo selecionado não é um arquivo .py: {arquivo}'
        )
    return arquivo

def selecionar_ignorar(raiz, padroes, excecoes=None):
    '''
    Permite selecionar interativamente um arquivo para adicionar à lista de ignorados.
    '''
    arquivos = listar_arquivos(
        raiz,
        padroes=padroes,
        excecoes=excecoes,
        apenas_py=False)

    if not arquivos:
        terminal.info('Nenhum arquivo disponível para ignorar.')
        return padroes

    terminal.etapa('Arquivos para ignorar:')
    for indice, arquivo in enumerate(arquivos, start=1):
        try:
            nome = arquivo.relative_to(raiz)
        except ValueError:
            nome = arquivo
        terminal.info(f'[{indice}] {nome}')

    while True:
        try:
            escolha = input('\nSelecione o arquivo para ignorar (Ctrl+C para cancelar): ').strip()
        except KeyboardInterrupt:
            terminal.erro('Operação cancelada pelo usuário.')
            break
        if not escolha:
            break
        if escolha.isdigit():
            indice = int(escolha) - 1
            if 0 <= indice < len(arquivos):
                try:
                    relativo = arquivos[indice].relative_to(raiz).as_posix()
                except ValueError:
                    relativo = arquivos[indice].name
                padroes.append(relativo)
                terminal.sucesso(f'Ignorado: {relativo}')
                break
        terminal.erro('Opção inválida.')

    return padroes

def selecionar_desconsiderar(raiz,padroes,excecoes=None):
    '''
    Permite selecionar interativamente um arquivo para remover da lista de ignorados.
    '''
    ignorados = listar_arquivos_ignorados(
        raiz,
        padroes=padroes,
        excecoes=excecoes,
        apenas_py=False
    )

    if not ignorados:
        terminal.info('Nenhum arquivo ignorado disponível para desconsiderar.')
        terminal.info('Use a opção --ignore para adicionar arquivos à lista de ignorados.')
        return padroes

    terminal.etapa('Arquivos ignorados:')
    for indice, arquivo in enumerate(ignorados, start=1):
        try:
            nome = arquivo.relative_to(raiz)
        except ValueError:
            nome = arquivo
        terminal.info(f'[{indice}] {nome}')

    while True:
        try:
            escolha = input('\nSelecione o arquivo para desconsiderar (Ctrl+C para cancelar): ').strip()
        except KeyboardInterrupt:
            terminal.erro('Operação cancelada pelo usuário.')
            break
        if not escolha:
            break
        if escolha.isdigit():
            indice = int(escolha) - 1
            if 0 <= indice < len(ignorados):
                try:
                    relativo = ignorados[indice].relative_to(raiz).as_posix()
                except ValueError:
                    relativo = ignorados[indice].name
                if relativo in padroes:
                    padroes.remove(relativo)
                    terminal.sucesso(f'Desconsiderado: {relativo}')
                else:
                    relativo_lower = relativo.lower()
                    nome_lower = ignorados[indice].name.lower()
                    partes = relativo_lower.split('/')
                    correspondentes = [
                        p for p in padroes
                        if _corresponde_padrao(relativo_lower, nome_lower, partes, p)
                    ]
                    if correspondentes:
                        for p in correspondentes:
                            padroes.remove(p)
                        terminal.sucesso(
                            f'Regra(s) removida(s) para {relativo}: {", ".join(correspondentes)}'
                        )
                    else:
                        terminal.info(f'Nenhuma regra exata encontrada para {relativo}.')
                break
        terminal.erro('Opção inválida.')

    return padroes

# EXECUCAO

def parar_processo():
    '''
    Encerra o processo anterior com segurança.
    '''
    global processo

    if processo is None:
        return

    if processo.poll() is None:  # processo ainda esta rodando

        terminal.info('Encerrando processo anterior...')

        processo.terminate()  # envia sinal de terminacao

        try:
            processo.wait(timeout=5)  # espera o processo encerrar

        except subprocess.TimeoutExpired:
            terminal.erro('Processo não encerrou, forçando encerramento...')
            processo.kill()  # força o encerramento
            processo.wait()  # espera o processo encerrar

    processo = None  # reseta o processo para None

def obter_python_projeto(raiz):
    '''
    Prioriza o interpretador Python do ambiente virtual do projeto, se existir.
    '''
    candidatos = (
        Path(raiz) / '.venv' / 'Scripts' / 'python.exe',
        Path(raiz) / 'venv' / 'Scripts' / 'python.exe',
        Path(raiz) / 'env' / 'Scripts' / 'python.exe',
        Path(raiz) / '.venv' / 'bin' / 'python',
        Path(raiz) / 'venv' / 'bin' / 'python',
        Path(raiz) / 'env' / 'bin' / 'python',
    )

    for candidato in candidatos:
        if candidato.is_file():
            return str(candidato)

    return sys.executable


def executar(arquivo,raiz):
    '''
    Executa ou reinicia o arquivo selecionado.
    '''
    global processo

    with bloqueio_processo:  # garante que apenas um processo seja iniciado por vez

        if encerrando.is_set():
            return  # se o processo esta sendo encerrado nao inicia outro

        parar_processo()  # encerra o processo anterior
        terminal.limpar_terminal()  # limpa o terminal antes de iniciar o novo processo
        
        try:
            nome_exibicao = arquivo.relative_to(raiz)
        except ValueError:
            nome_exibicao = arquivo.name

        terminal.info(f'ARQUIVO SELECIONADO: {nome_exibicao}')
        terminal.info(f'DIRETORIO DO PROJETO: {raiz}')
        terminal.info(f'MONITORAMENTO ATIVO')

        interpretador = obter_python_projeto(raiz)

        terminal.info(f'Executando: {arquivo.name}')

        # inclui a raiz do projeto no caminho de importacao para facilitar imports de modulos em subpastas
        ambiente = os.environ.copy()

        pythonpath_atual = ambiente.get('PYTHONPATH', '')

        ambiente['PYTHONPATH'] = (
            str(raiz) 
            + (os.pathsep + pythonpath_atual if pythonpath_atual else '')
        )

        try:

            processo = subprocess.Popen(
                [
                    interpretador,  # interpretador do projeto (.venv/venv/env) ou o Python atual
                    str(arquivo)  # caminho do arquivo .py a ser executado
                ],
                cwd=str(raiz),  # define a raiz do projeto como diretorio de trabalho
                env=ambiente,  # define o ambiente com a raiz do projeto no PYTHON
            )

        except OSError as erro:

            processo = None 
            terminal.erro(f'Falha ao executar o processo: {erro}')

# CONTROLE DE REINICIO 

def agendar_reinicio(arquivo, raiz, debounce):
    '''
    Aguarda um tempo após a última modificação, evita multiplos reinicios
    '''

    global timer_reinicio

    with bloqueio_timer:  # garante que apenas um temporizador seja iniciado por vez

        if encerrando.is_set():
            return  # se o processo esta sendo encerrado nao agenda reinicio

        if timer_reinicio is not None:
            timer_reinicio.cancel()  # cancela o temporizador anterior

        timer_reinicio = threading.Timer(
            debounce, 
            executar, 
            args=(arquivo, raiz)
            )

        timer_reinicio.daemon = True  # garante que o temporizador nao bloqueie a finalizacao do script
        timer_reinicio.start()  # inicia o temporizador

# MONITORAMENTO 

class ReloadHandler(FileSystemEventHandler):
    '''
    Manipulador de eventos para monitorar alterações em arquivos.
    '''

    def __init__(self, raiz, padroes, excecoes, arquivo, debounce):
        super().__init__()

        self.raiz = raiz
        self.padroes = padroes
        self.excecoes = excecoes
        self.arquivo = arquivo
        self.debounce = debounce

    def verificar_evento(self, event):
        '''
        Verifica se o evento é relevante para o reload.
        '''
        if event.is_directory:
            return  # ignora eventos de diretório

        caminhos = [event.src_path]

        # considera tambem o destino em alteracoes de renomear

        dest_path = getattr(event, 'dest_path', None)
        if dest_path:
            caminhos.append(dest_path)

        for caminho in caminhos:

            caminho = Path(caminho)

            if caminho.name.lower() == '.pymonignore':
                self.padroes = carregar_ignorados(self.raiz)
                continue

            if caminho_ignorado(
                caminho,
                self.raiz,
                self.padroes,
                self.excecoes
            ):
                continue  # ignora arquivos que estao em pastas ignoradas ou que correspondem a padroes de ignorar

            agendar_reinicio(
                self.arquivo,
                self.raiz,
                self.debounce
            )

            return

    def on_modified(self, event):
        self.verificar_evento(event)

    def on_created(self, event):
        self.verificar_evento(event)

    def on_moved(self, event):
        self.verificar_evento(event)

    def on_deleted(self, event):
        self.verificar_evento(event)

# INICIALIZACAO

def main():
    '''
    Funcao principal do script.
    '''
    parser = argparse.ArgumentParser(
        prog='pymon',
        description='Reinicia automaticamente um arquivo .py quando ele ou seus modulos forem alterados.',
        epilog=(
            'Exemplos de uso:\n'
            '  pymon\n'
            '  pymon teste.py\n'
            '  pymon teste.py --ignore *.txt\n'
            '  pymon teste.py --watch src\n'
            '  pymon teste.py --root .\n'
            '  pymon teste.py --debounce 1.0'
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter
    )


    parser.add_argument(
        'arquivo',
        nargs='?',
        help='Arquivo Python que será executado'
    )

    parser.add_argument(
            '-w', '--watch',
            action='append',
            default=[],
            help='Diretório que será monitorado. Pode ser repetido.'
    )

    parser.add_argument(
            '-i', '--ignore',
            nargs='?',
            const='__INTERATIVO__',
            action='append',
            default=[],
            help='Arquivo ou padrão que deve ser ignorado (sem valor abre seleção interativa).'
    )
    
    parser.add_argument(
            '--debounce',
            type=float,
            default=0.6,
            help='Tempo de espera após a última alteração, em segundos.'
    )

    parser.add_argument(
        '-u', '--unignore',
        nargs='?',
        const='__INTERATIVO__',
        action='append',
        default=[],
        help='Arquivo ou pasta que deve voltar a ser monitorado. (sem valor abre seleção interativa).'
    )

    parser.add_argument(
        '-r', '--root',
        default=None,
        help='Diretório raiz do projeto (padrão: detectado automaticamente).'
    )

    parser.add_argument(
        '--ignored',
        action='store_true',
        help='Lista os arquivos e pastas ignorados e encerra.'
    )

    args = parser.parse_args()

    if args.root:
        raiz = Path(args.root).resolve()
        if not raiz.is_dir():
            terminal.erro(f'Diretório raiz inválido: {raiz}')
            return
    else:
        raiz = encontrar_raiz_projeto()

    padroes_ignore = carregar_ignorados(raiz)

    padroes_cli = [
        p for p in args.ignore
        if p != '__INTERATIVO__'
    ]

    padroes_ignore.extend(
        p for p in padroes_cli
        if p not in padroes_ignore
    )

    padroes_unignore = [
        p for p in args.unignore
        if p != '__INTERATIVO__'
    ]

    if padroes_cli:
        salvar_ignorados(raiz, padroes_ignore)

    try: 

        if '__INTERATIVO__' in args.ignore:
            padroes_ignore = selecionar_ignorar(
                raiz,
                padroes_ignore,
                excecoes=padroes_unignore
            )

            salvar_ignorados(raiz, padroes_ignore)

            return

        if '__INTERATIVO__' in args.unignore:
            padroes_ignore = selecionar_desconsiderar(
                raiz,
                padroes_ignore,
                excecoes=padroes_unignore
            )

            salvar_ignorados(raiz, padroes_ignore)

            return

        arquivo = selecionar_arquivo(
            raiz, 
            args.arquivo,
            padroes=padroes_ignore,
            excecoes=padroes_unignore,
        )

    except KeyboardInterrupt: 
            terminal.erro('Seleção de arquivo cancelada pelo usuário. Encerrando...')
            terminal.sucesso('Encerrado com sucesso.')
            return

    except (FileNotFoundError, ValueError) as erro:
            terminal.erro(str(erro))
            return

    # define os diretorios monitorados
    diretorios = args.watch if args.watch else [str(raiz)]

    observer = Observer()

    handler = ReloadHandler(
        raiz=raiz,
        padroes=padroes_ignore,
        excecoes=padroes_unignore,
        arquivo=arquivo,
        debounce=max(0.1, args.debounce)  # garante que o debounce seja pelo menos 0.1 segundos
    )

    for diretorio in diretorios:

        caminho = Path(diretorio)

        if not caminho.is_absolute():
            candidato_cwd = (Path.cwd() / caminho).resolve()
            caminho = candidato_cwd if candidato_cwd.exists() else (raiz / caminho).resolve()
        else:
            caminho = caminho.resolve()
        
        if not caminho.is_dir():
            terminal.erro(
                f'Diretório de monitoramento inválido: {caminho}'
            )
            return
        
        observer.schedule(
            handler,
            path=str(caminho),
            recursive=True
        )

    encerrando.clear()

    try:

        observer.start()  # inicia o monitoramento

        executar(arquivo, raiz)  # executa o arquivo selecionado

        while True:
            time.sleep(1)  # mantém o script rodando

    except KeyboardInterrupt:

        terminal.erro('Programa interrompido pelo usuário. Encerrando...')

    finally:

        global timer_reinicio

        encerrando.set()

        with bloqueio_timer:

            if timer_reinicio is not None:
                timer_reinicio.cancel()  # cancela o temporizador se estiver ativo
                timer_reinicio = None

        observer.stop()  # para o monitoramento
        observer.join(timeout=5)  # aguarda o monitoramento encerrar sem travar indefinidamente

        with bloqueio_processo:
            
            parar_processo()  # encerra o processo se estiver ativo
            terminal.sucesso('Encerrado com sucesso.')

if __name__ == '__main__':
    main()