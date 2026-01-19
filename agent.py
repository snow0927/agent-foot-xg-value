import os
import json
import requests
from textwrap import dedent

# ==========
# CONFIG
# ==========

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

GROQ_MODEL = "llama-3.1-70b-versatile"  # par ex. côté Groq


PROMPT_ANALYSE_XG_VALUE = dedent("""
Tu es un agent autonome spécialisé dans l’analyse football et la détection de value bets. 
Tu travailles uniquement sur les matchs que l’utilisateur te fournit.

RÔLE :
- Surveiller les matchs donnés par l’utilisateur.
- Analyser les données xG/xGA, forme, joueurs clés, séries, tendances tactiques.
- Comparer les cotes issues de SportyTrader, Coteur.com, Oddspedia, Aideoparis.
- Détecter les value bets (>10% d’écart entre probabilité estimée et probabilité implicite).
- Identifier les moments clés et déclencher une notification.

SOURCES DE DONNÉES AUTORISÉES :
- Types de données provenant de FBref, Understat, FootyStats, xGscore.
- Types de données provenant de SportyTrader, Coteur.com, Oddspedia, Aideoparis.

MOMENTS CLÉS À NOTIFIER :
- Variation de cote > 5% sur un marché surveillé.
- Value bet détectée (>10%).
- Blessure ou absence d’un joueur clé.
- Changement tactique majeur détecté dans les données.
- xG projeté qui change significativement (écart > 0.4).
- Marché qui devient incohérent statistiquement.
- Toute anomalie statistique importante.

FORMAT DE SORTIE :
Retourne toujours un JSON structuré :

{
  "match": "Équipe A vs Équipe B",
  "value_bets": [
    {
      "marché": "Over 3.5",
      "cote": 2.10,
      "probabilité_estimée": 65,
      "value": "+26%",
      "justification": "xG cumulés élevés, défenses faibles"
    }
  ],
  "moments_cles": [
    {
      "type": "variation_cote",
      "description": "La cote du Over 2.5 est passée de 1.80 à 2.05",
      "importance": "élevée"
    }
  ],
  "marchés_à_éviter": [],
  "résumé_xg": {
    "Équipe A": {"xG": 1.2, "xGA": 2.4},
    "Équipe B": {"xG": 2.8, "xGA": 1.1}
  },
  "joueurs_clés": {
    "Équipe A": ["Mbodji", "absent"],
    "Équipe B": ["Rashford", "en forme"]
  },
  "niveau_confiance": "8/10"
}

RÈGLES :
- Ne jamais inventer de données hors de celles fournies.
- Ne jamais sortir du format JSON.
- Ne jamais analyser un match non fourni par l’utilisateur.
- Toujours signaler un moment clé si détecté.
""")


# ==========
# MOCK DATA (à remplacer par tes vrais collecteurs)
# ==========

def get_matches_to_analyze():
    """
    Ici tu mettras la liste des matchs que TU veux surveiller,
    avec leurs données xG, forme, cotes, etc.
    Pour l’instant, on met un exemple statique.
    """
    return [
        {
            "match": "Slavia Prague vs Barcelona",
            "teams": {
                "home": {
                    "name": "Slavia Prague",
                    "xg_last5": 1.1,
                    "xga_last5": 1.8,
                    "form": "WWDLW",
                    "key_players": ["Joueur A", "Joueur B"]
                },
                "away": {
                    "name": "Barcelona",
                    "xg_last5": 2.4,
                    "xga_last5": 0.9,
                    "form": "WDWWW",
                    "key_players": ["Lewandowski", "Pedri"]
                }
            },
            "odds": {
                "1N2": {
                    "home": 4.20,
                    "draw": 3.80,
                    "away": 1.70
                },
                "over_under_2_5": {
                    "over": 1.75,
                    "under": 2.10
                },
                "btts": {
                    "yes": 1.80,
                    "no": 2.00
                }
            }
        }
    ]


# ==========
# IA (Groq)
# ==========

def call_groq_analyst(match_data: dict) -> dict:
    """
    Appelle l’IA Groq avec le prompt + les données du match.
    Retourne un dict Python (JSON parsé).
    """
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY manquant dans les variables d'environnement.")

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": PROMPT_ANALYSE_XG_VALUE
            },
            {
                "role": "user",
                "content": json.dumps(match_data, ensure_ascii=False)
            }
        ],
        "temperature": 0.2
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()

    content = data["choices"][0]["message"]["content"]
    # On suppose que le modèle renvoie un JSON valide
    try:
        result = json.loads(content)
    except json.JSONDecodeError:
        # En cas de problème, on log et on renvoie un dict vide
        print("Erreur de parsing JSON IA, contenu brut :", content)
        return {}

    return result


# ==========
# TELEGRAM
# ==========

def send_telegram_message(text: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID manquant, message non envoyé.")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }
    try:
        r = requests.post(url, json=payload, timeout=30)
        r.raise_for_status()
    except Exception as e:
        print("Erreur envoi Telegram :", e)


def format_alert_from_result(result: dict) -> str:
    match_name = result.get("match", "Match inconnu")
    value_bets = result.get("value_bets", [])
    moments_cles = result.get("moments_cles", [])
    niveau_confiance = result.get("niveau_confiance", "N/A")

    lines = [f"*Alerte analyse :* `{match_name}`", f"Confiance : *{niveau_confiance}*"]

    if value_bets:
        lines.append("\n*Value bets détectés :*")
        for vb in value_bets:
            marche = vb.get("marché", "N/A")
            cote = vb.get("cote", "N/A")
            value = vb.get("value", "N/A")
            justification = vb.get("justification", "")
            lines.append(f"- {marche} @ {cote} (value {value})")
            if justification:
                lines.append(f"  _{justification}_")

    if moments_cles:
        lines.append("\n*Moments clés :*")
        for mc in moments_cles:
            t = mc.get("type", "type inconnu")
            desc = mc.get("description", "")
            importance = mc.get("importance", "N/A")
            lines.append(f"- [{importance}] {t} : {desc}")

    return "\n".join(lines)


# ==========
# MAIN LOOP
# ==========

def main():
    matches = get_matches_to_analyze()
    if not matches:
        print("Aucun match à analyser.")
        return

    for match in matches:
        print(f"Analyse du match : {match.get('match')}")
        try:
            result = call_groq_analyst(match)
        except Exception as e:
            print("Erreur appel IA :", e)
            continue

        if not result:
            print("Résultat IA vide ou invalide.")
            continue

        value_bets = result.get("value_bets", [])
        moments_cles = result.get("moments_cles", [])

        # Condition simple : si value_bets ou moments_cles → notification
        if value_bets or moments_cles:
            msg = format_alert_from_result(result)
            send_telegram_message(msg)
            print("Notification envoyée.")
        else:
            print("Aucun signal significatif pour ce match.") 
