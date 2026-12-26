## Monitor Python (`pymon`)

Monitor de arquivos com reinicialização automática de um script Python quando arquivos monitorados do projeto são modificados, criados, excluídos ou renomeados.

### Instalação

#### 1. Instalar em outro projeto (via GitHub)

Com o ambiente virtual (`.venv`) do seu projeto ativado:

```bash
pip install git+https://github.com/Marcos-Beck/Pymon.git
```

Para atualizar para a versão mais recente depois:

```bash
pip install --upgrade --force-reinstall git+https://github.com/Marcos-Beck/Pymon.git
```

#### 2. Instalar globalmente para usar em qualquer projeto (recomendado)

Com [`pipx`](https://pipx.pypa.io/) (isola as dependências do `pymon` sem poluir outros projetos):

```bash
pipx install git+https://github.com/Marcos-Beck/Pymon.git
```

Ou via `pip` no Python global:

```bash
pip install git+https://github.com/Marcos-Beck/Pymon.git
```

#### 3. Instalar a partir de uma cópia local (desenvolvimento)

Dentro da pasta do repositório:

```bash
pip install .
```

Ou em modo editável (alterações no código passam a valer imediatamente):

```bash
pip install -e .
```

> **Windows:** se o comando `pymon` não for reconhecido após instalar no Python global, verifique se a pasta `Scripts` do Python está no `PATH` do usuário ou execute via `py -m pymon`.

### 1. Inicialização

**Abrir o monitor com seleção interativa do arquivo `.py`:**

```bash
pymon
```

**Executar diretamente um arquivo específico:**

```bash
pymon main.py
```

Também é possível informar o caminho relativo ou absoluto:

```bash
pymon src/main.py
```

Alternativamente, é possível executar via módulo Python:

```bash
py -m pymon
```

### 2. Raiz do projeto e ambiente virtual

- A raiz do projeto é detectada automaticamente subindo a árvore de diretórios até encontrar um marcador (`.git`, `pyproject.toml`, `setup.py`, `setup.cfg` ou `requirements.txt`).
- Para definir a raiz manualmente, utilize `-r` / `--root`:

```bash
pymon main.py --root C:\caminho\do\projeto
```

- Ao executar o arquivo selecionado, o `pymon` prioriza automaticamente o interpretador do ambiente virtual do projeto (`.venv`, `venv` ou `env`), utilizando o Python atual (`sys.executable`) como fallback.

### 3. Monitoramento de diretórios

**Monitorar todo o projeto (padrão):**

```bash
pymon main.py
```

**Monitorar diretórios específicos:**

```bash
pymon main.py --watch src
pymon main.py -w src -w modules
```

O monitoramento é recursivo e reinicia o script para alterações em qualquer arquivo que não esteja ignorado.

### 4. Ignorar arquivos e pastas (`.pymonignore`)

As regras adicionadas via `-i` / `--ignore` são salvas no arquivo `.pymonignore` na raiz do projeto e recarregadas automaticamente sem precisar reiniciar o monitor.

**Seleção interativa de arquivo para ignorar (inclui extensões diferentes de `.py`):**

```bash
pymon -i
```

**Ignorar uma pasta, arquivo ou padrão diretamente:**

```bash
pymon -i logs
pymon -i auxiliar.py
pymon -i "*.csv"
pymon main.py -i tests -i "*.log"
```

> No PowerShell, mantenha padrões com `*` entre aspas para evitar expansão pelo shell.

O monitor já ignora automaticamente o `.pymonignore` e as seguintes pastas:

- `.git`
- `.venv`
- `venv`
- `env`
- `__pycache__`
- `build`
- `dist`
- `.pytest_cache`

### 5. Desconsiderar / liberar arquivos e pastas

**Seleção interativa para remover uma regra do `.pymonignore`:**

```bash
pymon -u
```

**Liberar um arquivo ou pasta na execução (prioridade sobre `.pymonignore`, `-i` e pastas padrão):**

```bash
pymon main.py --ignore logs --unignore logs/importante.py
pymon main.py --unignore .venv
```

### 6. Configurar o tempo de reinicialização (`--debounce`)

Define o intervalo de espera após a última alteração detectada (padrão: `0.6` s, mínimo: `0.1` s):

```bash
pymon main.py --debounce 1.0
```

### 7. Ajuda e encerramento

```bash
pymon --help
```

Para encerrar o monitor e o processo filho com segurança, pressione `CTRL + C`.

---

### Resumo dos parâmetros

| Parâmetro | Função |
|---|---|
| `arquivo` | Script Python (`.py`) que será executado |
| `-w`, `--watch` | Diretório monitorado (pode ser repetido) |
| `-i`, `--ignore` | Ignora arquivo/pasta/padrão (sem valor, abre seleção interativa) |
| `-u`, `--unignore` | Libera arquivo/pasta na execução (sem valor, remove regra do `.pymonignore`) |
| `-r`, `--root` | Define manualmente o diretório raiz do projeto |
| `--debounce` | Intervalo de espera para reinicialização em segundos |
| `-h`, `--help` | Exibe a ajuda da CLI |

### Testes

```bash
py -m unittest discover -s tests -v
```
