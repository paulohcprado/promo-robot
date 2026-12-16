# 🤝 Como Contribuir com o PromoRobot

Contribuições são muito bem-vindas — seja reportando bugs, melhorando seletores de lojas/coletores, adicionando categorias ou aperfeiçoando o Mini App!

## 1. Preparando o ambiente local
```bash
git clone https://github.com/paulohcprado/promo-robot.git
cd promo-robot
python -m venv .venv
# Linux/macOS:
.venv/bin/python -m pip install -r requirements.txt
# Windows:
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 2. Rodando os testes antes de abrir PR
```bash
# Linux/macOS:
.venv/bin/python -m pytest -v tests
# Windows:
.venv\Scripts\python.exe -m pytest -v tests
```
Todo Pull Request passa automaticamente pelo GitHub Actions ([.github/workflows/python-ci.yml](./.github/workflows/python-ci.yml)).

## 3. Padrão de branches e commits
Seguimos **Conventional Commits**:
- `feat:` nova funcionalidade (ex.: `feat(collectors): adiciona suporte a novo agregador`)
- `fix:` correção de bug (ex.: `fix(parser): ignora preço por parcela sem espaço`)
- `docs:` documentação
- `test:` adição ou melhoria de testes
- `chore:` manutenção, CI e dependências

## 4. Regras de ouro do projeto
- **Privacidade primeiro:** nunca adicione telemetria, links de afiliado hardcoded ou coleta de dados desnecessários.
- **Segurança multiusuário:** toda nova rota da API deve validar `get_current_user` e filtrar estritamente por `user["id"]`.
- **Nunca commite segredos:** `.env`, `data/*.db`, `*.session` e logs nunca devem entrar no Git.
