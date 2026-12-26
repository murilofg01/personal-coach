"""Reescreve o resumo com o Claude para soar como um treinador pessoal.

Opcional: se a biblioteca `anthropic` não estiver instalada, se não houver credencial
ou se a chamada falhar, o programa usa o texto padrão (nada deixa de ser enviado).
"""
from __future__ import annotations

import sys

MODELO = "claude-opus-5-5"

INSTRUCOES = """Você é o treinador pessoal do usuário: corredor amador que treina musculação e usa a pulseira Whoop.
Você recebe um resumo com números reais da Whoop e reescreve em português do Brasil, como uma mensagem de WhatsApp/Telegram.

Regras:
- Use SOMENTE os números do resumo. Nunca invente, arredonde de forma diferente ou estime dados novos.
- Mantenha todos os fatos importantes: sono e quanto faltou, peso, treinos e benefícios, progresso das metas e recomendação do dia.
- Tom: direto, motivador e humano, sem exagero. Fale com a pessoa ("você").
- Conecte os pontos quando fizer sentido (ex.: sono curto + recuperação amarela → por que pegar leve hoje).
- Termine com UMA ação prática para hoje.
- Use poucos emojis, parágrafos curtos, sem markdown pesado (no máximo *negrito* simples). Até ~1.200 caracteres.
- Não dê diagnóstico médico."""


def reescrever(texto: str, cfg: dict, tipo: str = "diário") -> str:
    ia = cfg.get("ia", {})
    if not ia.get("ativada"):
        return texto
    try:
        import anthropic
    except ImportError:
        print("[IA] Biblioteca 'anthropic' não instalada (pip install anthropic). Usando texto padrão.", file=sys.stderr)
        return texto

    pedido = f"Resumo {tipo} da Whoop para reescrever:\n\n{texto}"
    if ia.get("estilo"):
        pedido += f"\n\nPreferência de estilo do usuário: {ia['estilo']}"
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=ia.get("modelo", MODELO),
            max_tokens=16000,
            system=INSTRUCOES,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": pedido}],
        )
    except anthropic.AuthenticationError:
        print("[IA] Credencial da Anthropic inválida ou ausente. Usando texto padrão.", file=sys.stderr)
        return texto
    except anthropic.RateLimitError:
        print("[IA] Limite de uso atingido. Usando texto padrão.", file=sys.stderr)
        return texto
    except anthropic.APIStatusError as e:
        print(f"[IA] Erro da API ({e.status_code}). Usando texto padrão.", file=sys.stderr)
        return texto
    except anthropic.APIConnectionError:
        print("[IA] Sem conexão com a API. Usando texto padrão.", file=sys.stderr)
        return texto
    except TypeError:
        # A SDK lança TypeError quando não encontra nenhuma credencial.
        print("[IA] Nenhuma credencial da Anthropic configurada (ANTHROPIC_API_KEY ou 'ant auth login'). "
              "Usando texto padrão.", file=sys.stderr)
        return texto
    except Exception as e:  # a mensagem do dia nunca deve deixar de sair por causa da IA
        print(f"[IA] Falha inesperada ({type(e).__name__}). Usando texto padrão.", file=sys.stderr)
        return texto

    if resp.stop_reason == "refusal":
        return texto
    saida = "".join(b.text for b in resp.content if b.type == "text").strip()
    return saida or texto
