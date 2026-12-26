# Universal Digger

Captura vídeos e PDFs de uma sessão real do Chromium e organiza os downloads.
Use apenas com conteúdo que você tem direito de baixar, respeitando os termos do site.

## Rodar
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
python main.py                     # no Linux, instale também o pacote python3-tk
```
Rode sempre a partir da mesma pasta: `digger_profiles.json`, `digger_state.json` e
`downloads_global/` são criados nela. Para manter os dados antigos, copie esses três para cá.

`digger_state.json` guarda cookies e tokens da sua sessão. Não compartilhe.

## Estrutura
```
digger/
  app.py            filas, threads e inicialização
  config.py         caminhos e perfis
  core/             regras sem interface: media, store, downloader, auth
  browser/          Playwright: worker (rede e PDFs) e dom (títulos)
  ui/               theme, main_window, capture_table, folder_panel, filters_dialog
tests/              testes das regras
```

## Testar
```bash
pip install pytest ruff
pytest
ruff check .
```

## Atalhos
Enter baixar · F2 renomear · Del remover · Ctrl+Z desfazer · Ctrl+A tudo · Ctrl+C copiar URL · Ctrl+F filtrar
