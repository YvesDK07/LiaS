<div align="center">

<img src="lias/icone-192.png" width="112" alt="Logo de LiaS : une spirale lumineuse">

# LiaS

**Une seule interface pour ton IA locale, tes IA en ligne, tes notes et tes documents.**

![Windows](https://img.shields.io/badge/Windows-10%20et%2011-1f6feb)
![Python](https://img.shields.io/badge/Python-3.13%2B-3776ab)
![Licence](https://img.shields.io/badge/licence-MIT-2ea043)

[Installer](#installation) · [Fonctions](#ce-que-lias-sait-faire) · [Vie privée](#vie-privée-et-sécurité) · [Architecture](#comment-cest-fait) · [Limites](#limites-connues)

</div>

![Page d'accueil de LiaS](docs/captures/accueil.jpg)

LiaS est une application de bureau pour Windows. Elle parle à un modèle qui tourne sur ton PC avec [Ollama](https://ollama.com), et peut aussi utiliser des IA en ligne si tu ajoutes tes clés. Elle a été pensée pour un ordinateur portable ordinaire, avec une carte graphique de 6 Go.

Trois idées guident le projet :

- **Tes données restent chez toi.** Par défaut, l'IA locale répond sans rien envoyer.
- **Rien ne se fait sans ton accord.** Créer, modifier, supprimer ou lancer une commande demande toujours un clic, avec un aperçu.
- **Éteint veut dire éteint.** LiaS ne démarre pas avec Windows, et « Éteindre » arrête tout ce qu'elle a lancé.

> **English:** LiaS is a Windows desktop app that puts a local LLM (Ollama), optional cloud models, your Obsidian vault and your documents behind one interface. Python standard library back end, a single HTML page, no JavaScript framework. The interface is in French only.

## Ce que LiaS sait faire

| | |
|---|---|
| **Discuter** | Ollama, Mistral, Gemini, Claude, OpenAI et Qwen dans la même fenêtre. LiaS peut choisir l'IA selon la question. |
| **Travailler à deux IA** | En mode Duo, une IA en ligne conseille et l'IA locale garde tes documents. |
| **Chercher sur Internet** | Réponses avec leurs sources, ou recherche approfondie en plusieurs étapes. |
| **Lire tes documents** | PDF, images et dossiers entiers, par projet, avec les pages citées. |
| **Se servir de ton vault Obsidian** | Recherche par les mots et par le sens, création et rangement de notes, avec retour en arrière. Dans l'interface, ton vault s'appelle « MyBrain ». |
| **Réviser** | Fiches, quiz corrigés, calculs et sous-réseaux vérifiés par le programme. |
| **Suivre l'actualité** | Bulletins de veille sur tes sujets, avec un lien par information. |
| **Écouter et parler** | Dictée, lecture des réponses et transcription d'enregistrements, sur le PC. |
| **Lancer des agents** | Un plan que tu valides, des sous-agents aux droits limités, un arrêt immédiat. |
| **Ajouter des plugins** | Serveurs MCP, éteints tant que tu ne les as pas approuvés. |
| **Apprendre le pentest** | Repérage et scan avec Nmap, sur une cible autorisée seulement. |
| **Continuer sur Android** | La même LiaS sur ton téléphone, par ton réseau privé Tailscale. |

<table>
<tr>
<td width="50%"><img src="docs/captures/conversation.jpg" alt="Une conversation avec un tableau et du code"><br><sub>Une conversation avec l'IA locale</sub></td>
<td width="50%"><img src="docs/captures/veille.jpg" alt="La page Veille et ses sujets"><br><sub>La veille, sujet par sujet</sub></td>
</tr>
<tr>
<td><img src="docs/captures/pentest.jpg" alt="Le résultat d'un scan dans la page Pentest"><br><sub>Un scan expliqué, sur une machine de lab (exemple fictif)</sub></td>
<td><img src="docs/captures/bibliotheque.jpg" alt="La bibliothèque et ses pochettes dessinées"><br><sub>La bibliothèque des conversations</sub></td>
</tr>
</table>

## Installation

**Il te faut** Windows 10 ou 11, [Python 3.13 ou plus récent](https://www.python.org/downloads/) et [Ollama](https://ollama.com/download).

1. Sur cette page, clique sur **Code**, puis **Download ZIP**.
2. Fais un clic droit sur le zip, puis **Extraire tout**.
3. Dans le dossier extrait, double-clique sur **`Installer-LiaS.bat`**.

LiaS s'ouvre toute seule et ajoute un raccourci sur le Bureau et dans le menu Démarrer.

Ensuite, installe un modèle adapté à ta carte graphique, depuis **Réglages > Modèles** ou dans un terminal :

```powershell
ollama pull qwen3.5:4b
```

<details>
<summary><b>Lancer LiaS sans l'installer</b></summary>

```powershell
py -3 -m pip install -r requirements.txt
py -3 lias\lias.py
```

Les paquets sont facultatifs : sans eux, LiaS démarre mais ne lit ni les PDF, ni les images, ni les sous-titres. Les outils de voix se téléchargent depuis **Réglages > Voix**.

| Variable | Rôle | Valeur par défaut |
|---|---|---|
| `LIAS_PORT` | Port local de l'interface | `8765` |
| `LIAS_DONNEES` | Dossier des données | `%USERPROFILE%\.lias` |
| `LIAS_ABONNEMENTS` | `1` allume Claude Code et Antigravity ([à lire avant](#abonnements-claude-et-google)) | éteint |

</details>

<details>
<summary><b>Mettre à jour ou désinstaller</b></summary>

**Mettre à jour :** télécharge le nouveau zip et relance `Installer-LiaS.bat`. L'ancienne version est gardée dans « LiaS sauvegardes », et tes données ne bougent pas.

**Désinstaller :** clique sur **Éteindre**, puis supprime le dossier de LiaS et ses deux raccourcis. Tes conversations, réglages et clés sont dans `%USERPROFILE%\.lias` : supprime ce dossier seulement si tu ne veux rien garder.

</details>

## Vie privée et sécurité

| Ce que tu utilises | Ce qui sort de ton PC |
|---|---|
| IA locale (Ollama) | Rien de tes messages |
| Recherche Internet | Les mots cherchés et les pages ouvertes |
| IA en ligne | Ton message et ce que tu joins. LiaS demande avant d'envoyer des notes ou des documents |
| Dictée et transcription | Rien, une fois les outils téléchargés |
| Page Pentest | Affiché avant chaque action |

- L'interface n'écoute que sur `127.0.0.1`, avec un jeton neuf à chaque lancement.
- Les clés API sont chiffrées avec ton compte Windows (DPAPI).
- Le téléphone passe par Tailscale et doit être appairé. Certaines pages, comme Pentest, lui sont fermées.
- L'IA a pour consigne de traiter une page web, un document ou un plugin comme une donnée, jamais comme un ordre. Si elle se laisse piéger, l'action attend quand même ton accord.

> [!WARNING]
> LiaS est un projet personnel. **Elle n'a pas été auditée par un expert en sécurité.** Elle peut lire des fichiers et lancer des commandes avec ton accord : relis chaque demande, et n'expose jamais son port sur Internet. Pour signaler une faille, vois [SECURITY.md](SECURITY.md).

### La page Pentest

Elle sert à apprendre, sur des machines qui t'appartiennent ou avec l'accord de leur propriétaire.

- Les adresses privées (lab, machine virtuelle, CTF par VPN) demandent une confirmation du périmètre.
- Un site public demande une preuve de contrôle par une ligne DNS.
- LiaS repère et explique. Elle n'exploite pas de faille, ne sature aucun service et ne cherche rien sur des personnes.

Scanner une machine sans autorisation est illégal. Tu restes responsable de tes tests.

### Abonnements Claude et Google

Le code contient des connexions à **Claude Code** et à **Antigravity**, installés sur ton PC avec ton propre compte. Elles sont **éteintes par défaut**, car ces services encadrent leur usage depuis d'autres applications. Lis leurs conditions avant de les allumer avec `LIAS_ABONNEMENTS=1` :

- [Claude Code : cadre légal](https://code.claude.com/docs/en/legal-and-compliance)
- [Antigravity : questions fréquentes](https://antigravity.google/docs/faq)

LiaS ne lit et ne garde aucun jeton de connexion de ces services. Les clés API restent la voie prévue pour les applications tierces.

## Comment c'est fait

```mermaid
flowchart LR
    P["Page HTML unique"] <-->|"127.0.0.1, jeton"| S["Serveur Python"]
    T["Téléphone Android"] <-->|"Tailscale"| S
    S --> O["Ollama, sur le PC"]
    S --> E["IA en ligne, si tu ajoutes une clé"]
    S --> D["Notes et documents autorisés"]
    S --> A["Actions, après ton accord"]
```

Le serveur utilise la bibliothèque standard de Python. L'interface tient dans un seul fichier, sans framework ni étape de compilation.

| Fichier | Rôle |
|---|---|
| `lias.py` | Serveur, conversations, accords |
| `index.html` | Toute l'interface |
| `outils.py`, `exact.py`, `reseau.py` | Lecture du PC, calculs et sous-réseaux exacts |
| `cerveau.py`, `rangement.py`, `cours.py` | Vault Obsidian : lire, ranger, compléter |
| `documents.py`, `images.py`, `photos.py` | PDF, scans et images |
| `recherche.py`, `enquete.py`, `veille.py` | Internet et actualité |
| `agents.py`, `plugins.py`, `skills.py` | Agents, serveurs MCP, méthodes réutilisables |
| `voix.py`, `transcrire.py` | Dictée, lecture, transcription |
| `cyber.py` | Page Pentest et contrôle du périmètre |
| `telephone.py` | Appairage et accès Android |
| `extinction.py` | Arrêt complet |

Un principe revient partout : **le programme vérifie, pas l'IA.** Un petit modèle se trompe souvent. Les calculs, les sources citées, les numéros de faille et les droits sont donc contrôlés par du code.

## Limites connues

- Interface en français seulement.
- Windows seulement. Les tests automatiques du projet tournent sous Linux avec Chromium, et ne sont pas publiés ici.
- Un petit modèle local peut inventer. Vérifie ce qui compte.
- Avec 6 Go de mémoire vidéo, un seul modèle tourne à la fois.
- PC éteint, pas d'accès depuis le téléphone ni de veille.

## Crédits

- Police : [Google Sans Flex](https://github.com/googlefonts/googlesans-flex), sous licence SIL OFL 1.1 ([texte](lias/police-LICENCE.txt)).
- LiaS s'appuie sur [Ollama](https://ollama.com), [Nmap](https://nmap.org), [Tailscale](https://tailscale.com), [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) et [Piper](https://github.com/OHF-Voice/piper1-gpl). Ils ne sont pas inclus dans ce dépôt et gardent leur propre licence.
- Conçu et dirigé par Yves de Kerros. Code écrit avec l'aide de Claude, d'Anthropic.

LiaS n'est ni affiliée à ces entreprises et projets, ni approuvée par eux.

## Licence

[MIT](LICENSE). Tu peux utiliser, modifier et partager LiaS, sans garantie.
