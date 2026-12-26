# Whoop Coach: seu resumo diário da Whoop em português

Todo dia de manhã, este programa lê seus dados da Whoop (recuperação, sono, treinos e peso) e envia uma mensagem como esta:

```
Bom dia, Murilo! ☀️ Seu resumo Whoop de 09/12/2026:

🔋 Recuperação de hoje: 58% (faixa 🟡 amarela).
   Variabilidade cardíaca (VFC) de 62 ms, 10% acima da sua média de 7 dias — sinal de sistema nervoso descansado.

😴 Seu corpo descansou por 6h40 (de 7h30 na cama).
   Para estar 100% recuperado você precisava de 8h25 — faltaram 1h45 de sono.
   👉 Hoje à noite: mire em 8h15 de sono — deite por volta das 21:13 para acordar às 06:30.

⚖️ Seu peso diminuiu 450 g de ontem para hoje (78,5 kg), provavelmente por conta do seu treino de corrida (485 kcal)...

🏋️ Treinos de ontem:
   • Corrida: 39 min, esforço 12,5, 485 kcal, 7,0 km (pace 5:36/km).
   • Musculação: 55 min, esforço 8,7, 299 kcal.
     Seu treino de bíceps e costas vai te fortalecer e acelerar sua evolução na corrida: ...

🎯 Correr até o Rio de Janeiro: você já percorreu 36,8 de 430 km — 8,6% da meta (prazo 30/06/2027).
   Você está 20,5 km à frente do ritmo planejado. 🚀
   Para chegar lá: 13,6 km por semana até o prazo.

💡 Recomendação: recuperação moderada. Treine, mas sem ir ao limite...
```

Só precisa de Python 3.10 ou mais novo. Não há dependências para instalar.

Para ver como fica sem configurar nada:

```bash
python3 -m whoop_coach hoje --demo --data 2026-12-09
```

## ⚡ Instalação automática (recomendado)

Você só precisa fazer duas coisas:

1. **Instale o Python** (3.10 ou mais novo): https://www.python.org/downloads. No Windows, marque **"Add Python to PATH"** durante a instalação.
2. **Abra o terminal nesta pasta e rode o instalador:**
   - Mac/Linux: `python3 instalar.py`
   - Windows: clique com o botão direito na pasta → "Abrir no Terminal" → `python instalar.py`

O instalador pergunta suas informações pessoais (nome, horários, treinos e prova) e cuida do resto:
- abre o site da Whoop e diz exatamente o que preencher;
- cria a conexão com o seu robô do Telegram e descobre sozinho para onde enviar as mensagens;
- conecta a sua conta Whoop (você só clica em "Autorizar");
- manda uma **mensagem de teste** com os seus dados reais;
- **agenda o envio diário** no horário que você escolher (launchd no Mac, Agendador de Tarefas no Windows, cron no Linux).

Para mudar qualquer coisa depois, rode o instalador de novo. Enter mantém o que já estava configurado. Se algo falhar, o erro fica salvo em `dados/log.txt`, e o robô também te avisa no Telegram.

---

As seções abaixo explicam o funcionamento por dentro e a configuração manual. Quem usou o instalador não precisa ler.

## 1. Crie um app no portal de desenvolvedor da Whoop

1. Acesse https://developer-dashboard.whoop.com e entre com a sua conta Whoop.
2. Crie um time (se pedir) e depois **Create App**.
3. Marque os escopos: `read:recovery`, `read:cycles`, `read:workout`, `read:sleep`, `read:profile`, `read:body_measurement` e `offline`.
4. Em **Redirect URIs**, coloque `http://localhost:8080/callback`.
5. Copie o **Client ID** e o **Client Secret**.

## 2. Configure

```bash
cp config.example.json config.json
```

No `config.json`, ajuste:

- **`plano_musculacao`**: o que você treina em cada dia da semana. A Whoop registra só "musculação", sem o grupo muscular, então é daqui que vêm os benefícios de cada treino.
- **`metas`**: sua prova. O exemplo já traz a **Meia Maratona do Rio (21 km) em 29/05/2027**. O festival da Maratona do Rio 2027 vai de 27 a 30 de maio, e a meia costuma ser no sábado: confirme a data no seu kit e ajuste se precisar. Em `"tempo_alvo"`, coloque o tempo que você quer fazer (ex.: `"1:55"`) ou deixe vazio. Com a prova configurada, a mensagem diária mostra:
  - contagem regressiva e **fase do treino** (base → construção → pico → polimento → semana da prova), com uma dica de cada fase;
  - seu **maior longão** das últimas 2 semanas e o **alvo da semana**. O longão sobe ~1 km por semana até ~19 km, 3 semanas antes da prova, e depois diminui;
  - **previsão do seu tempo** nos 21 km, calculada pelos seus treinos recentes, e o pace necessário para a sua meta.
- **`horario_acordar`**: usado para sugerir a hora de deitar.

As credenciais ficam em variáveis de ambiente, nunca no código:

```bash
export WHOOP_CLIENT_ID="..."
export WHOOP_CLIENT_SECRET="..."
```

## 3. Autorize (uma vez só)

```bash
python3 -m whoop_coach login
```

O navegador abre, você autoriza e os tokens ficam salvos em `dados/tokens.json`. A partir daí eles se renovam sozinhos.

## 4. Escolha onde receber a mensagem

**Telegram (recomendado, chega no celular):**
1. No Telegram, fale com o **@BotFather**, mande `/newbot` e copie o token.
2. Mande qualquer mensagem para o seu bot novo e abra `https://api.telegram.org/bot<TOKEN>/getUpdates` para ver o seu `chat.id`.
3. Defina as variáveis:
   ```bash
   export TELEGRAM_BOT_TOKEN="..."
   export TELEGRAM_CHAT_ID="..."
   ```

**E-mail (Gmail):** crie uma [senha de app](https://myaccount.google.com/apppasswords) e defina `EMAIL_REMETENTE`, `EMAIL_SENHA_APP` e, se quiser, `EMAIL_DESTINO`. No `config.json`, use `"canais": ["email"]` (ou `["telegram", "email"]` para os dois).

## 5. Uso no dia a dia

```bash
python3 -m whoop_coach hoje --enviar               # gera e envia
python3 -m whoop_coach hoje --peso 78.4 --enviar   # informa o peso de hoje
python3 -m whoop_coach treino "pernas e glúteos"   # corrige o que você treinou ontem
```

### Sobre o peso
A Whoop guarda só o peso **atual** (o que você digita no app), não um histórico diário. Por isso o programa salva um registro por dia em `dados/peso.json`. Para a comparação "de ontem para hoje" funcionar, você precisa atualizar o peso todo dia: no app da Whoop ou com `--peso`.

## 6. Tendências todos os dias

A mensagem diária já traz um bloco **📈 Seus últimos 7 dias**. Ele compara os últimos 7 dias com os 7 anteriores (recuperação, VFC, sono médio e quanto faltou, km corridos, treinos de força e peso), avisa quando o volume de corrida sobe mais de 10% e indica o **foco da semana**. Como a janela anda um dia por vez, a tendência é atualizada todo dia, sem esperar o domingo.

Se um dia você quiser o relatório completo da semana, rode `python3 -m whoop_coach semana`. Ele não é agendado.

## 7. Mensagens escritas por IA (opcional)

Com a IA ligada, o Claude reescreve o resumo como um treinador pessoal: conecta os dados ("dormiu pouco e a recuperação está amarela, por isso hoje é dia de pegar leve") e termina com uma ação prática. Ele usa **só os números reais da Whoop**, sem inventar nada.

1. Instale a biblioteca: `pip install anthropic`
2. Faça login com `ant auth login` (conta do Claude Console, separada do claude.ai) ou defina `ANTHROPIC_API_KEY` com uma chave criada em https://platform.claude.com.
3. No `config.json`, mude `"ia": {"ativada": true}`. Em `"estilo"`, descreva o tom que você prefere.

Se a IA falhar por qualquer motivo (sem internet, sem crédito, chave errada), a mensagem padrão é enviada mesmo assim. Para desligar a IA só numa execução, use `--sem-ia`. O custo estimado fica em torno de US$ 0,50 a US$ 1 por mês (uma chamada curta por dia).

## 8. Automatize (todo dia às 8h)

No Mac, o instalador usa o launchd (se o Mac estiver dormindo, a mensagem sai quando ele acordar). Deixe a pasta do projeto em `~/whoop-coach`: o macOS bloqueia tarefas automáticas dentro de Documentos, Mesa e Downloads.

No Linux, rode `crontab -e` e adicione:

```
0 8 * * * cd /caminho/para/whoop-coach && WHOOP_CLIENT_ID=... WHOOP_CLIENT_SECRET=... TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... /usr/bin/python3 -m whoop_coach hoje --enviar >> dados/log.txt 2>&1
```

No Windows, use o Agendador de Tarefas com o mesmo comando.

> O computador precisa estar ligado nesse horário. Para rodar 24h, use um servidor barato ou um Raspberry Pi. Rode em uma máquina só: a Whoop troca o token a cada renovação, e duas cópias brigariam pelo mesmo token.

## Estrutura

| Arquivo | O que faz |
|---|---|
| `whoop_coach/whoop_api.py` | Login OAuth e leitura da API Whoop v2 |
| `whoop_coach/mensagem.py` | Regras que transformam números em texto (edite aqui para mudar o tom ou adicionar análises) |
| `whoop_coach/semana.py` | Resumo semanal e comparação com a semana anterior |
| `whoop_coach/ia.py` | Reescrita opcional da mensagem com o Claude |
| `whoop_coach/envio.py` | Envio por Telegram e e-mail |
| `config.json` | Seus dados pessoais, plano de treino e metas |
| `dados/` | Tokens, histórico de peso e dados brutos de cada dia (não compartilhe esta pasta) |
