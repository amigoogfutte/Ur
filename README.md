# Ur

Vækkeur til Home Assistant med datoer, hvor det ikke skal ringe. iPhonens eget ur står for lyden.

- Alarmer på ugedage eller en enkelt dato
- Fridage: tryk på en dag i kalenderen, læg en periode ind, eller vælg helligdage
- Genvejen "Ur" på iPhonen kalder `ur.hent` og opretter det næste døgns alarmer i Apples Ur-app
- Entiteter til automationer: Næste alarm, Morgenalarm i dag/i morgen og Ringer i dag/i morgen (morgen = før kl. 12)
- Besked kl. 21:30, hvis iPhonen ikke har hentet de rigtige alarmer

## Installation
1. Markedsplads → tilføj `amigoogfutte/Ur` som integration, hent den, og genstart Home Assistant
2. Indstillinger → Enheder og tjenester → Tilføj integration → **Ur**
3. Åbn `/ur-start` i Safari → Del → **Føj til hjemmeskærm**
4. Følg vejledningen under ⚙️ i appen
