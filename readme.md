by the one n only aaryn!!

# m2d bridge

a simple apple music to discord rich presence bridge.

m2d bridge connects apple music on your iphone to your discord profile, showing what you're listening to, including the song title, artist, album, cover art, and playback progress.

music information is sent through an ios shortcut to a python server, which handles updating your discord activity.

also any issues report in discord.gg/aaryn

## features

- apple music integration
- discord rich presence
- song title and artist display
- album information
- album artwork lookup
- playback progress timer
- automatic activity updates
- lightweight python backend

## how it works

1. an ios shortcut grabs your current apple music information.
2. the shortcut sends it to the m2d bridge api.
3. the python server processes the information.
4. discord rich presence displays your currently playing music.

## requirements

- iphone with apple music
- discord desktop
- python 3.10+
- discord application
- ios shortcuts
- accessible api endpoint

## installation

clone the repository:

```bash
git clone https://github.com/okaaryn/m2d-bridge.git
cd m2d-bridge
```

install dependencies:

```bash
pip install -r requirements.txt
```

create a `.env` file and configure your settings:

```env
DISCORD_CLIENT_ID=your_discord_client_id
API_HOST=127.0.0.1
API_PORT=8787
```

start the bridge:

```bash
python main.py
```

## iphone setup

1. open the shortcuts app on your iphone.
2. create a shortcut named `m2d update`.
3. use the get current song action to retrieve your apple music information.
4. configure a `get contents of url` action.
5. set the method to `POST`.
6. set the request body to `JSON`.
7. send your song information to your bridge api endpoint.

use the following endpoint:

```text
https://your-api-url/api/v1/playback
```

once configured, run the shortcut while apple music is playing.

## api endpoints

| method | endpoint | description |
|---|---|---|
| GET | `/` | api status |
| GET | `/health` | connection status |
| POST | `/api/v1/playback` | update currently playing song |
| POST | `/api/v1/clear` | clear discord activity |
| GET | `/api/v1/debug/latest` | inspect latest playback data |

## notes

- discord desktop must be running for rich presence to work.
- the bridge uses discord rpc through `pypresence`.
- ios shortcuts currently require manual execution or supported automations.
- song changes and playback state updates depend on shortcut triggers.
- album artwork is looked up using apple's itunes search api when a usable artwork url isn't provided.

## credits

made by [okaaryn](https://github.com/okaaryn).
