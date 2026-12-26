# Celani Studio (ad generator)

FastAPI app on Railway (`celani-ad-generator` / service `adgen`), live at adgen-production-7ac6.up.railway.app.
Tabs: Concept Roadmap, Voiceover, Drama, Animation, Native, Advertorial, Listicle, Song, Yapper, Podcast, agent, accounts.

- No API keys live in this repo. Keys are read on the server from env vars / the /data volume.
- Deploys push the app folder to the volume and restart (`deploy.sh`, kept outside this repo because it holds the admin key).
