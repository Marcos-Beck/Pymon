import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pymon import monitor


class TestMonitor(unittest.TestCase):
    def test_encontrar_raiz_projeto_por_marcador(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / 'pyproject.toml').write_text('', encoding='utf-8')
            subpasta = raiz / 'src' / 'modulo'
            subpasta.mkdir(parents=True)

            self.assertEqual(monitor.encontrar_raiz_projeto(subpasta), raiz)

    def test_encontrar_raiz_projeto_fallback_sem_marcador(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp).resolve() / 'avulsa'
            pasta.mkdir()
            # Garante que nao suba para marcadores fora da pasta temporaria se houver
            with patch.object(monitor, 'MARCADORES_RAIZ', ('__marcador_inexistente__',)):
                self.assertEqual(monitor.encontrar_raiz_projeto(pasta), pasta)

    def test_listar_arquivos_todo_projeto(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / 'app.py').write_text('', encoding='utf-8')
            (raiz / 'src').mkdir()
            (raiz / 'src' / 'core.py').write_text('', encoding='utf-8')
            (raiz / 'tests').mkdir()
            (raiz / 'tests' / 'test_app.py').write_text('', encoding='utf-8')
            (raiz / '__pycache__').mkdir()
            (raiz / '__pycache__' / 'cached.py').write_text('', encoding='utf-8')

            encontrados = monitor.listar_arquivos(raiz)
            relativos = [p.relative_to(raiz).as_posix() for p in encontrados]

            self.assertEqual(relativos, ['app.py', 'src/core.py', 'tests/test_app.py'])

            encontrados_sem_tests = monitor.listar_arquivos(raiz, padroes=['tests'])
            relativos_sem_tests = [
                p.relative_to(raiz).as_posix() for p in encontrados_sem_tests
            ]
            self.assertEqual(relativos_sem_tests, ['app.py', 'src/core.py'])

            ignorados = monitor.listar_arquivos_ignorados(raiz, padroes=['tests'])
            relativos_ignorados = [
                p.relative_to(raiz).as_posix() for p in ignorados
            ]
            self.assertEqual(relativos_ignorados, ['tests/test_app.py'])

    def test_caminho_ignorado_e_unignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            arquivo_test = raiz / 'tests' / 'helper.py'
            arquivo_venv = raiz / '.venv' / 'lib.py'

            self.assertTrue(monitor.caminho_ignorado(arquivo_test, raiz, ['tests']))
            self.assertFalse(
                monitor.caminho_ignorado(arquivo_test, raiz, ['tests'], ['tests'])
            )
            self.assertTrue(monitor.caminho_ignorado(arquivo_venv, raiz, []))
            self.assertTrue(monitor.caminho_ignorado(raiz / '.pymonignore', raiz, []))
            self.assertFalse(
                monitor.caminho_ignorado(arquivo_venv, raiz, [], ['lib.py'])
            )

    def test_reload_handler_respeita_unignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            alvo = raiz / 'main.py'
            auxiliar = raiz / 'auxiliar.py'
            alvo.write_text('', encoding='utf-8')
            auxiliar.write_text('', encoding='utf-8')

            handler = monitor.ReloadHandler(
                raiz=raiz,
                padroes=['*.py'],
                excecoes=['auxiliar.py'],
                arquivo=alvo,
                debounce=0.2,
            )

            evento = MagicMock()
            evento.is_directory = False
            evento.src_path = str(auxiliar)
            del evento.dest_path

            with patch.object(monitor, 'agendar_reinicio') as mock_agendar:
                handler.verificar_evento(evento)
                mock_agendar.assert_called_once_with(alvo, raiz, 0.2)

    def test_selecionar_arquivo_erro_sem_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            with self.assertRaises(FileNotFoundError) as ctx:
                monitor.selecionar_arquivo(raiz, 'inexistente.py')
            self.assertIn('Arquivo não encontrado', str(ctx.exception))
            self.assertNotIn('None', str(ctx.exception))

    def test_pymon_executavel_de_qualquer_pasta(self):
        executavel = shutil.which('pymon')
        if not executavel:
            scripts_dir = Path(sysconfig.get_path('scripts'))
            nome = 'pymon.exe' if os.name == 'nt' else 'pymon'
            candidato = scripts_dir / nome
            self.assertTrue(candidato.exists(), f'Executável não encontrado em {candidato}')
            executavel = str(candidato)

        with tempfile.TemporaryDirectory() as tmp:
            res_cli = subprocess.run(
                [executavel, '--help'],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_cli.returncode, 0)
            self.assertIn('usage: pymon', res_cli.stdout)

            res_mod = subprocess.run(
                [sys.executable, '-m', 'pymon.monitor', '--help'],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_mod.returncode, 0)
            self.assertIn('usage: pymon', res_mod.stdout)

    def test_selecionar_ignorar_interativo(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / 'app.py').write_text('', encoding='utf-8')
            (raiz / 'auxiliar.py').write_text('', encoding='utf-8')

            padroes = []
            with patch('builtins.input', return_value='2'):
                resultado = monitor.selecionar_ignorar(raiz, padroes)

            self.assertEqual(resultado, ['auxiliar.py'])

    def test_reload_handler_recarrega_pymonignore_sem_reiniciar(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            alvo = raiz / 'main.py'
            csv = raiz / 'dados.csv'
            pymonignore = raiz / '.pymonignore'
            alvo.write_text('', encoding='utf-8')
            csv.write_text('', encoding='utf-8')
            pymonignore.write_text('dados.csv\n', encoding='utf-8')

            handler = monitor.ReloadHandler(
                raiz=raiz,
                padroes=[],
                excecoes=[],
                arquivo=alvo,
                debounce=0.2,
            )

            evento_ignore = MagicMock()
            evento_ignore.is_directory = False
            evento_ignore.src_path = str(pymonignore)
            evento_ignore.dest_path = ''

            evento_csv = MagicMock()
            evento_csv.is_directory = False
            evento_csv.src_path = str(csv)
            evento_csv.dest_path = ''

            with patch.object(monitor, 'agendar_reinicio') as mock_agendar:
                handler.verificar_evento(evento_ignore)
                mock_agendar.assert_not_called()
                self.assertEqual(handler.padroes, ['dados.csv'])

                handler.verificar_evento(evento_csv)
                mock_agendar.assert_not_called()

    def test_reload_handler_ignora_dest_path_vazio(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            alvo = raiz / 'main.py'
            csv = raiz / 'tests' / 'temp' / 'test.csv'
            csv.parent.mkdir(parents=True)
            alvo.write_text('', encoding='utf-8')
            csv.write_text('', encoding='utf-8')

            handler = monitor.ReloadHandler(
                raiz=raiz,
                padroes=['tests/temp/test.csv'],
                excecoes=[],
                arquivo=alvo,
                debounce=0.2,
            )

            evento = MagicMock()
            evento.is_directory = False
            evento.src_path = str(csv)
            evento.dest_path = ''

            with patch.object(monitor, 'agendar_reinicio') as mock_agendar:
                handler.verificar_evento(evento)
                mock_agendar.assert_not_called()

    def test_selecionar_desconsiderar_por_padrao(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            pasta = raiz / 'temp'
            pasta.mkdir()
            (pasta / 'auxiliar.py').write_text('', encoding='utf-8')

            with patch('builtins.input', return_value='1'):
                resultado = monitor.selecionar_desconsiderar(raiz, ['temp'])

            self.assertEqual(resultado, [])

    def test_agendar_reinicio_aplica_debounce(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            alvo = raiz / 'main.py'
            alvo.write_text('', encoding='utf-8')
            monitor.encerrando.clear()

            with patch.object(monitor, 'executar') as mock_executar:
                monitor.agendar_reinicio(alvo, raiz, 0.15)
                monitor.agendar_reinicio(alvo, raiz, 0.15)
                monitor.agendar_reinicio(alvo, raiz, 0.15)
                import time
                time.sleep(0.35)
                self.assertEqual(mock_executar.call_count, 1)

    def test_obter_python_projeto_prioriza_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            self.assertEqual(monitor.obter_python_projeto(raiz), sys.executable)

            venv_python = raiz / '.venv' / 'Scripts' / 'python.exe'
            venv_python.parent.mkdir(parents=True)
            venv_python.write_text('', encoding='utf-8')
            self.assertEqual(monitor.obter_python_projeto(raiz), str(venv_python))

    def test_pymonignore_trata_oserror(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            arquivo = raiz / '.pymonignore'
            arquivo.write_text('temp\n', encoding='utf-8')

            with patch.object(Path, 'read_text', side_effect=PermissionError('negado')):
                self.assertEqual(monitor.carregar_ignorados(raiz), [])

            with patch.object(Path, 'write_text', side_effect=PermissionError('negado')):
                monitor.salvar_ignorados(raiz, ['temp'])

    def test_selecionar_ignorar_propaga_keyboard_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / 'app.py').write_text('', encoding='utf-8')
            with patch('builtins.input', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    monitor.selecionar_ignorar(raiz, [])

    def test_selecionar_desconsiderar_propaga_keyboard_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / 'app.py').write_text('', encoding='utf-8')
            with patch('builtins.input', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    monitor.selecionar_desconsiderar(raiz, ['app.py'])


if __name__ == '__main__':
    unittest.main()
