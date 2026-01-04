\
# Cofre de Códigos (PostgreSQL) — salvar e compartilhar snippets por link

## ✅ O que faz
- Salva vários códigos (snippets) com **título**, **linguagem**, **descrição** e **código**
- Tudo fica **privado** (precisa login)
- Você pode gerar um **link público** para **1 código específico** (e revogar quando quiser)
- Interface bonita com editor (CodeMirror) + destaque de sintaxe (Prism)

## 1) Requisitos
- Python 3.10+ (recomendado 3.11 ou 3.12)
- PostgreSQL (você já tem)

## 2) Configurar ambiente (Windows)
```bat
cd cofre_de_codigos
python -m venv .venv
.venv\Scripts\activate
python -m pip install -U pip
pip install -r requirements.txt
```

## 3) Variáveis de ambiente
Crie um arquivo **.env** (na mesma pasta do app.py) com:

```env
DATABASE_URL=postgresql://codigo_xnhz_user:pYg67gcA5glBBnvYNvMWl6FtCRr1DLgE@dpg-d5cs741r0fns73a51v40-a/codigo_xnhz
SECRET_KEY=troque-por-uma-chave-bem-grande
```

> Observação: o sistema converte automaticamente `postgresql://` para `postgresql+psycopg://` (psycopg3).

## 4) Rodar
```bat
python app.py
```
Abra: http://127.0.0.1:5000

### Primeiro acesso
Se não existir usuário, a tela vai permitir criar o **admin** (primeira conta).

## 5) Deploy (ex.: Render)
Comando start recomendado:
```bash
gunicorn app:app --bind 0.0.0.0:$PORT
```
E setar as variáveis `DATABASE_URL` e `SECRET_KEY` no painel.

## Segurança
- Login com senha hash (Werkzeug)
- CSRF simples por sessão nos POSTs
- Link público é um token aleatório e pode ser revogado


## Problema comum (host não resolve)
Se aparecer `failed to resolve host dpg-...`, você está usando a **Internal Database URL** do Render.
Para rodar no seu PC, use a **External Database URL** (Render → Postgres → Connect).



## Link curto (para escrever na lousa)
- Os links agora ficam em: `/c/ABC123` (6 caracteres, fácil de copiar/escrever).
- Se você quiser que o link completo saia com um domínio fixo, configure:
```env
PUBLIC_BASE_URL=https://seu-dominio.com
```
