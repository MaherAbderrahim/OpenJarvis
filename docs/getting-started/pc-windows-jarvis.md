# Jarvis sur PC Windows : Google Workspace, voix humaines et veille « OK Jarvis »

Ce guide décrit l'installation complète de ce fork sur un PC **Windows 11** :
les outils Google Workspace (Gmail, Drive, Calendar, Tasks, Contacts), un
catalogue de voix humaines (hommes et femmes), la veille vocale « OK Jarvis »
et le démarrage automatique du PC.

Tout fonctionne **en local** : le modèle de langage tourne sur votre GPU via
Ollama, la reconnaissance vocale via faster-whisper, la synthèse vocale via
les voix neurales de Windows 11 ou Kokoro.

---

## 1. Ce que ce fork ajoute

| Fonctionnalité | Détail |
|---|---|
| **Outils Google Workspace** | 16 outils de lecture **et d'écriture** : Gmail, Drive, Calendar, Tasks, Contacts. L'agent envoie un mail, crée un rendez-vous, lit un fichier. |
| **Catalogue de voix** | ~350 voix (19 françaises) : voix neurales Windows 11, Kokoro, Edge TTS, et SAPI5 en secours. Choix depuis la Console. |
| **Veille « OK Jarvis »** | Un daemon écoute en permanence. « OK Jarvis » ouvre la dictée, un second « OK Jarvis » envoie la commande à l'agent, qui répond à voix haute. |
| **Démarrage automatique** | L'application et la veille vocale démarrent à l'ouverture de session Windows. |
| **Raccourcis de Bureau** | **Jarvis** (logo) démarre tout, **Arrêter Jarvis** (bouton rouge) coupe tout — veille vocale, API, interface et moteur Ollama — et désactive le démarrage automatique. |

---

## 2. Prérequis

- **Windows 11** (les voix neurales OneCore sont livrées avec Windows 11 ; sur
  Windows 10 seul SAPI5 est disponible).
- **[uv](https://docs.astral.sh/uv/)** — gestionnaire de paquets Python.
- **[Ollama](https://ollama.com/)** — moteur de modèles locaux.
- Un GPU NVIDIA (12 Go de VRAM suffisent pour un modèle 9B quantifié q8).

```powershell
winget install astral-sh.uv
winget install Ollama.Ollama
```

---

## 3. Installation

```powershell
git clone https://github.com/MaherAbderrahim/OpenJarvis.git
cd OpenJarvis

uv sync --extra desktop --extra voice --extra voice-windows --extra channel-gmail
```

| Extra | Rôle |
|---|---|
| `desktop` | API FastAPI + interface web + faster-whisper (micro). |
| `voice` | Kokoro (voix neurales locales) + lecture/écriture audio. |
| `voice-windows` | Voix neurales Windows 11 (`winsdk`). |
| `channel-gmail` | Client Google API (nécessaire aux outils Workspace). |
| `voice-wake` | Si vous n'utilisez pas `desktop` mais voulez la veille vocale. |
| `voice-edge` | Facultatif : les voix Edge (cloud). |

Puis démarrez le modèle local :

```powershell
ollama pull qwen3.5:9b-q8_0
```

---

## 4. Brancher Google Workspace

Les jetons OAuth sont stockés **hors du dépôt**, dans
`%USERPROFILE%\.openjarvis\connectors\`. Rien de secret n'est versionné.

```powershell
jarvis connect gmail         # Gmail
jarvis connect gdrive        # Google Drive
jarvis connect gcalendar     # Google Calendar
jarvis connect gcontacts     # Google Contacts
jarvis connect google_tasks  # Google Tasks
```

Chaque connecteur a sa propre autorisation OAuth : ouvrez l'URL affichée dans
le navigateur et acceptez l'accès. Les jetons sont stockés **hors du dépôt**,
dans `%USERPROFILE%\.openjarvis\connectors\`. Rien de secret n'est versionné.

Vérification :

```powershell
jarvis connect --list        # les connecteurs doivent indiquer « connected »
```

Une fois le jeton stocké, les 16 outils sont utilisables par l'agent.

```powershell
jarvis ask "Quels sont mes 3 derniers mails non lus ?"
jarvis ask "Envoie un mail a moi-meme avec le sujet Test Jarvis."
```

### Les 16 outils

| Domaine | Outils |
|---|---|
| **Gmail** | `gmail_search_emails`, `gmail_get_thread`, `gmail_list_unread`, `gmail_send_email`, `gmail_modify_email` |
| **Drive** | `gdrive_search_files`, `gdrive_get_document`, `gdrive_list_recent` |
| **Calendar** | `calendar_get_events_today`, `calendar_search_events`, `calendar_next_meeting`, `calendar_create_event`, `calendar_delete_event` |
| **Tasks** | `google_tasks_list` |
| **Contacts** | `contacts_find`, `contacts_get_info` |

Les outils d'écriture sont activables/désactivables dans la section
**Outils** de la Console. Ils exigent la capacité `NETWORK_FETCH`.

> **Note de sécurité.** « Envoie un mail à moi-même » fonctionne : l'adresse
> de l'agent est résolue automatiquement depuis le profil Gmail connecté.

---

## 5. Les voix

### 5.1 Où les changer

Dans la Console : **http://127.0.0.1:5173/console** → onglet **Voix**.

![Console — onglet Voix](../../assets/console-voix.png)

Vous y trouverez : recherche, filtre « Français uniquement », filtre genre, aperçu
audio (**Écouter**) et **Appliquer**. La sélection est écrite dans
`%USERPROFILE%\.openjarvis\config.toml` :

```toml
[speech]
backend = "faster-whisper"
model = "base"
device = "cpu"
compute_type = "int8"
tts_backend = "windows"
voice_id = "windows:Microsoft Julie"
voice_speed = 1.0
```

### 5.1 bis Où changer la voix (en 10 secondes)

Il y a **deux endroits**, et ils font la même chose :

| Où | Comment |
|---|---|
| **Dans le chat** | Bouton **🔊 + nom de la voix** à gauche du micro, en bas de la fenêtre de discussion. Ouvrez-le, cochez « Français uniquement », cliquez une voix : c'est appliqué immédiatement. |
| **Console → onglet « Voix »** | <http://127.0.0.1:5173/console> → onglet **Voix**. Plus complet : aperçu audio, vitesse, filtre par genre et par moteur. |

Le choix est **immédiat** : il s'applique à la prochaine réponse du chat
**et** à la voix du daemon de veille, sans redémarrer Jarvis. Les 20 voix
françaises sont listées dans le catalogue ; `windows` (Julie, Paul,
Hortense), `kokoro` (Dora, Alex, Santa) et `edge` (13 voix) sont
disponibles.

En ligne de commande :

```powershell
# Choisir la voix (identifiant préfixé = voix + moteur)
curl -X PUT http://127.0.0.1:8000/v1/speech/tts/voice `
  -H "Content-Type: application/json" `
  -d '{"voice_id":"windows:Microsoft Paul","speed":1.0}'
```

> ⚠️ Les voix `edge` sont **cloud** : le texte est envoyé à Microsoft. Les
> voix `windows` et `kokoro` sont locales et ne quittent jamais la machine.

### 5.2 Les moteurs

| Moteur | Voix | Caractère | Exécution |
|---|---|---|---|
| `windows` | Hortense, Julie, Paul | neural | **locale** |
| `kokoro` | Dora, Alex, Santa (+ ~30 autres langues) | neural | **locale** (modèle 82 Mo) |
| `edge` | 318 voix, dont 13 FR (Denise, Henri, Vivienne…) | neural | **cloud** |
| `sapi` | voices système | legacy (robotique) | locale, secours |

`voice_id` porte le préfixe du moteur : `windows:Microsoft Julie`,
`kokoro:pf_dora`, `edge:fr-FR-HenriNeural`. Un identifiant préfixé désigne
donc **à la fois** la voix et le moteur.

### 5.3 Voix françaises recommandées

| Voix | Genre | Moteur | Note |
|---|---|---|---|
| **Microsoft Julie** | F | windows | **Par défaut** — la plus naturelle, latence 0,3 s |
| Microsoft Paul | M | windows | Voix masculine locale |
| Microsoft Hortense | F | windows | Voix féminine locale |
| Dora | F | kokoro | Alternative locale, très douce |
| Alex / Santa | M | kokoro | Alternatives masculines locales |
| fr-FR-DeniseNeural | F | edge | Excellente, mais **cloud** |
| fr-FR-HenriNeural | M | edge | Idem |

> Les voix `edge` envoient le texte à Microsoft. Les six voix neurales
> locales (`windows` + `kokoro`) ne quittent jamais votre machine.

### 5.4 En ligne de commande

```powershell
# Lister les voix disponibles
jarvis ask "..."        # la voix configurée est utilisée automatiquement
```

L'API expose le catalogue complet :

```powershell
curl http://127.0.0.1:8000/v1/speech/tts/voices
```

---

## 6. La veille vocale « OK Jarvis »

### 6.1 Lancer le daemon

```powershell
jarvis wake
```

> ⚠️ Si vous comptez ensuite relancer `jarvis gui`, préférez
> `python -m openjarvis.cli wake` : `jarvis gui` démarre l'API avec `uv run`,
> qui réinstalle les scripts de console du venv. Un daemon lancé depuis
> `jarvis.exe` tient ce fichier ouvert et l'installation échoue
> (`os error 32`), l'API ne démarre alors pas. C'est aussi pourquoi
> `start-jarvis.ps1` lance le daemon via le module Python.

Le daemon affiche :

```
Veille vocale active — dites « OK jarvis », puis votre commande, puis « OK jarvis ».
```

### 6.2 Le cycle

```
        « OK Jarvis »
             │
             ▼
      ┌─────────────┐        « OK Jarvis »        ┌──────────────┐
      │   VEILLE    │ ─────────────────────────▶  │   DICTÉE     │
      │  (idle)     │                            │ (listening)  │
      └─────────────┘                            └──────────────┘
             ▲                                        │      │
             │                                        │      ▼
             │  5 min de silence                    │   l'agent
             └────────────────────────────────────────┘   exécute
                                                          la tâche
                                                              │
                                                              ▼
                                                    réponse lue à voix haute
```

1. **« OK Jarvis »** (aussi « Hey/Salut Jarvis ») → le daemon dit « Je vous écoute ».
2. Vous dictez votre commande.
3. **Un second « OK Jarvis »** → la commande part vers l'agent, qui dit
   « Je m'en occupe » puis travaille.
4. L'agent utilise les outils (y compris Google Workspace) et **la réponse est dite à voix haute**.
5. **5 minutes de silence** → la commande en cours est abandonnée, le daemon se rendort.

### 6.3 Interrompre Jarvis en plein milieu

**Dites « OK Jarvis » pendant qu'il parle : la réponse s'arrête net** (la
coupe prend une trentaine de millisecondes) et une nouvelle dictée
commence.

Cela fonctionne dans les deux sens :

- pendant la **lecture** de la réponse → la voix se tait ;
- pendant que l'**agent réfléchit** → la réponse en préparation est
  abandonnée, elle ne sera pas dite.

Le daemon continue d'écouter le micro pendant qu'il parle et qu'il
réfléchit : c'est ce qui rend l'interruption possible. Pour la même
raison, la voix de l'assistant entendue par le micro est reconnue comme
un écho et ne réveille pas le daemon.

### 6.4 Plusieurs phrases d'activation

Par défaut, le daemon reconnaît « OK **jarvis** ». Vous pouvez lui
ajouter d'autres mots — par exemple « OK **mongol** » :

```toml
# ~/.openjarvis/config.toml
[speech]
wake_words = "mongol"
```

La liste est séparée par des virgules. L'option `--also-wake` fait la
même chose pour une session particulière :

```powershell
python -m openjarvis.cli wake --also-wake mongol
```

Chaque mot de la liste réveille le daemon **et** clôt la dictée en
cours. Le premier mot reste celui de `--wake-word` (`jarvis` par
défaut).

### 6.4 bis Parler d'un seul souffle

On ne fait pas de pause avant de dire « OK mongol » : la phrase de
réveil arrive souvent **à la fin** de ce que vous avez dit. Le daemon
sépare alors les deux :

| Vous dites | Ce qui se passe |
|---|---|
| « OK mongol » | Le daemon se réveille et attend votre demande. |
| « Quel temps fait-il ? OK mongol » | La demande part **immédiatement**, la phrase de réveil est retirée de la commande. |
| « OK mongol, quel temps fait-il ? » | Le daemon se réveille, garde la demande, et attend la phrase de réveil qui l'enverra. |

Autrement dit : un mot de réveil **en tête** ouvre l'écoute, un mot de
réveil **en fin de phrase** envoie la commande.

Un nom qui ressemble au mot de veille ne déclenche rien : « envoie un
mail **à** Jarvis » est traité comme une demande normale.

### 6.5 Options

| Option | Défaut | Rôle |
|---|---|---|
| `--wake-word TEXT` | `jarvis` | Le mot qui réveille (« OK **jarvis** »). |
| `--also-wake TEXT` | — | Autre mot qui réveille, répétable. |
| `--timeout FLOAT` | `300` | Secondes de silence avant abandon. |
| `--silence FLOAT` | `1.3` | Secondes de silence qui clôturent une phrase. |
| `--energy FLOAT` | `30` | Seuil de détection de la voix (RMS), relatif au bruit de fond. |
| `--language TEXT` | `fr` | Langue de transcription ; `auto` pour laisser Whisper décider. |
| `--model TEXT` | `small` | Modèle faster-whisper du daemon (`base`, `small`, `medium`). |
| `--no-exec` | — | Transcrit sans exécuter l'agent (pour tester). |
| `--no-speak` | — | N'annoncer pas les réponses. |
| `--no-ack` | — | Ne pas dire « Je m'en occupe » avant la réponse. |
| `--log-file PATH` | `~/.openjarvis/wake.log` | Journal du daemon. |

Un fichier `~/.openjarvis/wake.pid` empêche deux daemons de tourner en
même temps.

Le signal du micro d'un portable est très faible : chaque phrase capturée
est donc **remontée en volume** avant la transcription, et un filtre de
silence décide de ce qui est réellement de la parole. Sans ce filtre,
Whisper inventerait des phrases à partir du bruit de fond.

La voix du daemon est **relue à chaque réponse** : une voix choisie dans
la Console s'applique donc à la veille vocale sans redémarrer le daemon.

### 6.6 Limitations connues

- Le daemon **garde le micro ouvert** : le test micro de la Console peut se
  concurrencer à lui.
- Le mot de veille est détecté par Whisper, donc ~0,4 s de latence après la
  fin de la phrase.
- La détection est faite sur le texte transcrit : évitez de prononcer
  « Jarvis » au milieu d'une autre phrase.

---

## 7. Démarrage automatique

### 7.1 Le lanceur

`start-jarvis.ps1` à la racine du dépôt démarre tout : Ollama (si absent),
l'API, l'interface web et la veille vocale.

```powershell
.\start-jarvis.ps1              # interface + veille vocale + navigateur
.\start-jarvis.ps1 -Startup     # mode silencieux (démarrage automatique)
.\start-jarvis.ps1 -NoWake      # sans la veille vocale
.\start-jarvis.ps1 -NoBrowser   # sans ouvrir le navigateur
```

### 7.2 Le raccourci « Démarrage » de Windows

Créez un raccourci vers :

```
powershell.exe -ExecutionPolicy Bypass -WindowStyle Hidden -File "<chemin>\OpenJarvis\start-jarvis.ps1" -Startup
```

dans le dossier

```
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\
```

À l'ouverture de session, OpenJarvis démarre en arrière-plan, la veille
vocale s'active, et vous n'avez rien à lancer.

Vous pouvez aussi déposer un raccourci **Jarvis** sur le Bureau : un
double-clic ouvre l'application et le navigateur.

### 7.3 Les deux raccourcis du Bureau

`scripts/install-shortcuts.ps1` crée (ou recrée) les raccourcis :

| Raccourci | Icône | Ce qu'il fait |
|---|---|---|
| **Jarvis** (Bureau) | le logo du projet | démarre tout : Ollama, l'API, l'interface, la veille vocale |
| **Arrêter Jarvis** (Bureau) | un bouton rouge d'arrêt | **arrête tout** et désactive le démarrage automatique |

```powershell
.\scripts\install-shortcuts.ps1              # Bureau + démarrage automatique
.\scripts\install-shortcuts.ps1 -NoAutostart # Bureau seulement
```

### 7.4 Arrêter tout, pour de bon

`stop-jarvis.ps1` coupe la veille vocale, l'API, l'interface et le moteur
Ollama, puis vérifie que les ports 8000, 5173 et 11434 sont libérés.

```powershell
.\stop-jarvis.ps1                    # arrête tout, le redémarrage auto reste
.\stop-jarvis.ps1 -DisableAutostart  # arrête tout ET désactive le démarrage auto
.\stop-jarvis.ps1 -Silent            # sans « Appuyez sur Entrée » à la fin
```

Avec `-DisableAutostart`, les raccourcis de démarrage sont déplacés vers
`%USERPROFILE%\.openjarvis\autostart-disabled\` : au prochain allumage du PC,
ni Jarvis ni Ollama ne se lancent.

Pour tout réactiver d'un coup :

```powershell
.\start-jarvis.ps1 -EnableAutostart   # remet les raccourcis et démarre
```

> Le raccourci **Arrêter Jarvis** du Bureau utilise `-DisableAutostart` :
> c'est bien l'arrêt « une fois pour toutes ». Relancez ensuite
> `.\start-jarvis.ps1 -EnableAutostart` pour tout remettre.

### Ce que le démarrage automatique a obtenu

Le lanceur écrit un rapport sur disque après chaque démarrage :

```
%USERPROFILE%\.openjarvis\boot-report.txt
```

Il indique l'état des trois services (API, interface, moteur), celui de la
veille vocale, le catalogue de voix et les connecteurs Google. Pratique pour
vérifier d'un coup d'œil ce qui a démarré, et pour conserver une trace même si
la session interactive ne reprend pas.

---

## 8. Dépannage

### « CUDA error: shared object initialization failed »

Le runner CUDA d'Ollama meurt au chargement sur les GPU Blackwell
(RTX 50xx) quand le pilote est empoisonné. Le moteur détecte l'erreur,
décharge le runner cassé, attend 5 s et **réessaie** tout seul.

Si cela persiste :

```powershell
nvidia-smi -r          # réinitialise le pilote (coupe les apps GPU ouvertes)
```

> ⚠️ `nvidia-smi -r` ferme les applications qui utilisent le GPU (navigateur,
> jeux, Discord). Relancez-les ensuite.

Prévention, variables d'environnement **User** :

```
OLLAMA_FLASH_ATTENTION=0
OLLAMA_CONTEXT_LENGTH=16384
OLLAMA_KEEP_ALIVE=10m
OLLAMA_MAX_LOADED_MODELS=1
```

### Le daemon ne réagit pas

```powershell
Get-Content ~\.openjarvis\wake.log -Tail 30
```

- Micro muet → baissez `--energy`.
- Mot de veille mal reconnu → essayez `--wake-word jarvis` (défaut) ou
  `--wake-word hey`.
- Phrases inventées dans le journal → le filtre de silence a été
  contourné ; vérifiez que `--model` n'est pas sur `auto`.
- Un autre daemon tourne déjà → le message « La veille vocale est déjà
  active » s'affiche ; arrêtez l'autre processus ou utilisez `--force`.

### La Console ne voit aucune voix

```powershell
jarvis doctor
```

Si le moteur `windows` est absent : `uv sync --extra voice-windows`.
Si `kokoro` est absent : `uv sync --extra voice`.

### « uv is required to start the API with desktop dependencies »

`uv` n'est pas dans le PATH de la session. Ajoutez son dossier :

```powershell
$env:PATH = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe;$env:PATH"
```

### « failed to remove file …\Scripts\jarvis.exe »

`jarvis gui` démarre l'API avec `uv run`, qui réinstalle les scripts de console
du venv. Si un daemon de veille lancé depuis `jarvis.exe` tient encore ce
fichier, l'installation échoue et l'API ne démarre pas. Arrêtez le daemon et
relancez, ou lancez-le avec `python -m openjarvis.cli wake`.

---

## 9. Commandes utiles

```powershell
jarvis gui                     # interface web (http://127.0.0.1:5173)
jarvis ask "..."               # une question, avec outils
jarvis wake                    # veille vocale
jarvis connect                 # brancher Google Workspace
jarvis doctor                  # diagnostic complet
jarvis config                  # lire/modifier la configuration
```

Endpoints utiles :

| Endpoint | Rôle |
|---|---|
| `GET /v1/speech/tts/voices` | Catalogue complet (353 voix). |
| `PUT /v1/speech/tts/voice` | Choisir la voix (`{"voice_id": "…", "speed": 1.0}`). |
| `POST /v1/speech/synthesize` | Texte → WAV (`audio/wav`). |
| `POST /v1/speech/transcribe` | Audio → texte. |
| `GET /v1/connectors/{id}/sync` | Resynchroniser un connecteur. |

---

## 10. Sécurité et vie privée

- Aucun jeton, `refresh_token` ou `client_secret` n'est versionné : tout vit
  dans `%USERPROFILE%\.openjarvis\` (hors dépôt).
- Les outils Google sont soumis au système de capacités : ils exigent
  `NETWORK_FETCH` et peuvent être désactivés.
- Le modèle de langage, la transcription et les voix neurales locales ne
  quittent jamais la machine. Seules les voix `edge` envoient le texte à
  Microsoft.
