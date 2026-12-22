[![en](https://img.shields.io/badge/lang-en-red.svg)](README.md)
[![fr](https://img.shields.io/badge/lang-fr-yellow.svg)](README.fr.md)

# RTSP Audio Event Recorder

`rtsp-audio-event-recorder` enregistre l'audio d'un flux RTSP (typiquement un module audio AXIS comme le C8110 ou le P8221), détecte les événements sonores et les enregistre en MP3 avec étiquettes ID3. Il peut envoyer une notification HTML par courriel à chaque événement et alerter une adresse de support en cas de défaillance du flux.

Il est conçu pour tourner en service permanent, une instance par flux, sous `systemd`.

## Fonctionnalités

- Capture audio RTSP en TCP ou UDP, avec reconnexion automatique.
- Détection d'événements combinant un modèle Silero VAD et un seuil RMS.
- Segmentation des événements avec rognage des silences, rotation de session et gestion de la continuité.
- Conversion MP3 avec étiquettes ID3 (artiste/score/piste issus de la configuration).
- Notifications HTML multilingues par courriel, avec repli automatique en texte brut.
- Alertes d'erreur de flux vers une adresse de support, limitées en débit.
- Un fichier PID par instance pour empêcher les exécutions en double.
- Installeur `systemd` multi-instances.

## Prérequis

- Linux avec Python **3.9+**.
- Binaires système : **ffmpeg** (dont **ffprobe**) et **id3v2**.
- Modules Python (dans un environnement virtuel) : **numpy**, **soundfile**, **torch**, **torchaudio**, épinglés dans `requirements.txt`.
- Le modèle Silero VAD est téléchargé depuis `torch.hub` au premier lancement (épinglé au tag `v6.2.3` ; accès réseau nécessaire une fois).
- Un serveur SMTP pour les notifications (p. ex. un Postfix local sur `localhost:25`).

## Installation

```bash
git clone https://github.com/stefaweb/rtsp-audio-event-recorder.git
cd rtsp-audio-event-recorder
./install.sh
```

`install.sh` comporte deux phases. La commande ci-dessus lance la phase **venv**, qui :

- vérifie Python ≥ 3.9 et les binaires système requis ;
- crée `~/logs` et `~/web` ;
- crée un environnement virtuel dans `~/.venvs` (surchargeable : `VENV_PATH=/chemin ./install.sh`) ;
- installe les modules Python épinglés (`requirements.txt`) dans cet environnement.

Lancez la phase venv avec l'utilisateur qui exécutera le service (p. ex. un utilisateur dédié `recorder`) ; elle refuse de s'exécuter en root. La phase **systemd** (`sudo ./install.sh systemd`, voir plus bas) installe les services. Utilisez `./install.sh --help` pour l'usage complet.

## Configuration

Copiez la configuration d'exemple et modifiez-la :

```bash
cp rtsp_audio_event_recorder.conf rtsp_audio_event_recorder-moninstance.conf
```

Principaux paramètres (voir le fichier d'exemple pour la liste complète et les commentaires) :

| Paramètre | Description |
|---|---|
| `PREFIX` | Nom utilisé pour les fichiers, l'artiste ID3 et dans les courriels. |
| `RTSP_URL` | URL RTSP, p. ex. `rtsp://hote:554/axis-media/media.amp`. Peut inclure les identifiants. |
| `RTSP_USER` / `RTSP_PASSWORD` | Optionnel : identifiants ajoutés à `RTSP_URL`, mot de passe URL-encodé (`@`, `:`, `/` acceptés). Un `%` littéral s'écrit `%%`. |
| `RTSP_TRANSPORT` | `tcp` (recommandé) ou `udp`. |
| `SAMPLE_RATE` / `CHANNELS` | Format de capture (défaut `16000` / `1`). |
| `VAD_THRESHOLD` / `RMS_THRESHOLD` | Sensibilité de détection. |
| `MIN_SOUND_DURATION`, `MAX_EVENT_DURATION`, `MAX_SILENCE_DURATION`, `EVENT_CONTINUITY_SEC` | Minutage des événements. |
| `MAX_SESSION_DURATION` | Force une nouvelle session après ce nombre de secondes. |
| `ENABLE_MP3_CONVERSION`, `KEEP_FINAL_WAV` | Options de sortie. |
| `HOME_DIR`, `OUTPUT_DIR`, `TEMPLATE_DIR` | Chemins du système de fichiers. |
| `ENABLE_EVENT_EMAILS`, `LANG`, `ERROR_MAIL_INTERVAL` | Comportement et langue des courriels. |
| `EMAIL_FROM`, `EMAIL_TO`, `EMAIL_TO_SUPPORT` | Expéditeur, destinataire, destinataire des erreurs. |
| `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Réglages SMTP. |
| `DOWNLOAD_LINK`, `URL_SERVER`, `URL_LIVE`, `WEB_LOGIN`, `WEB_PWD` | Liens et identifiants affichés dans les courriels. |
| `LOG_LEVEL`, `LOG_FILE` | Journalisation. |
| `STATE_FILE` | Fichier d'état mis à jour à chaque bloc audio, pour une supervision externe (p. ex. Xymon). |

## Exécution

### Manuellement

```bash
source ~/.venvs/bin/activate
python rtsp_audio_event_recorder.py -f rtsp_audio_event_recorder-moninstance.conf
```

### En service systemd (multi-instances)

Placez une configuration par flux dans `~/rtsp_audio_configs/`, nommée `rtsp_audio_event_recorder-<instance>.conf`. Ajustez `install-systemd.conf` (utilisateur cible, home, chemin de l'environnement virtuel, dossier des configurations), puis lancez la phase **systemd** de `install.sh` en root :

```bash
sudo ./install.sh systemd                   # installe/active/redémarre toutes les instances
sudo ./install.sh systemd -c moninstance    # une seule instance
sudo ./install.sh systemd -d                # retire toutes les instances
sudo ./install.sh systemd -d -c moninstance # retire une instance
```

L'installeur génère un gabarit `rtsp_audio_event_recorder@.service`, le copie dans `/etc/systemd/system/` seulement s'il a changé, lance `daemon-reload`, puis active et redémarre chaque instance. Gérez les instances avec les commandes `systemctl` habituelles :

```bash
systemctl status rtsp_audio_event_recorder@moninstance.service
journalctl -u rtsp_audio_event_recorder@moninstance.service -f
```

## Modèles de courriel

Les modèles sont dans `recorder_templates/`, un jeu par langue (suffixe `.fr`, `.us`, `.de`, …). `LANG` dans la configuration choisit la langue, avec un repli vers les modèles `.us` quand un modèle `LANG` manque :

- `email_subject_file_html.<lang>` / `email_body_file_html.<lang>` — notification d'événement ;
- `email_subject_error_html.<lang>` / `email_body_error_html.<lang>` — alerte d'erreur de flux ;
- `minutes.<lang>` / `seconds.<lang>` — libellés singulier/pluriel des durées.

Variables remplacées à l'envoi :

| Variable | Signification |
|---|---|
| `{PREFIX}` | Nom de l'instance. |
| `{AMPLITUDE_ADJUSTMENT}` | Score de l'événement (RMS). |
| `{SOUND_LENGTH}` | Durée de l'événement. |
| `{INPUT_THRESHOLD}` | Seuil de suppression automatique. |
| `{DOWNLOAD_LINK}` | Lien direct vers le MP3. |
| `{URL_SERVER}` | Index Web des enregistrements. |
| `{URL_LIVE}` | URL du flux en direct. |
| `{WEB_LOGIN}` / `{WEB_PWD}` | Identifiants du site de stockage. |
| `{ERROR_MSG}` / `{TIMESTAMP}` | Message d'erreur et horodatage (modèles d'erreur). |

## Journaux

Chaque instance écrit dans `LOG_FILE` (défaut `~/logs/rtsp_audio_event_recorder-<PREFIX>.log`). Un fichier `recorderlogs` d'exemple est fourni pour `/etc/logrotate.d/` (utilise `copytruncate`).

Chaque instance met aussi à jour `STATE_FILE` (défaut `~/state/rtsp_audio_event_recorder-<PREFIX>.state`) à chaque bloc audio, pour une supervision d'activité externe.

## Licence

GNU General Public License v3.0 — voir [LICENSE](LICENSE).
