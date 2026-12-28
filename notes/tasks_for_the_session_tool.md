ideas for the session tool
===
# introduction
snorri has three tool components
1. campaign preparation tool: run before a gaming session, where the game world is designed and expanded.
2. session assistance and logging tool: run during a session, where the player actions and game world changes are logged.
3. session clear up tool: where a session log is merged into the game world.

# session assistance and logging tool

the primary function of the session assistance tool is to provide the game master a game world look up function (a kind of a wikipedia of places, people, items, cultures, etc) as needed based on where and what the player characters are interacting with the world. in short:
1. fact look-up: e.g. `$ snorri look @bram @asa`, `$ snorri look @tavern` 
2. on-command dice rolling: e.g. `$ snorri roll 4d12`
3. event logging: e.g. `$ snorri log visited @tavern`
(note that syntax is not fixed yet and may vary from examples above)

## future ideas:
beyond lookup, dice, and logging, a gm aid can help with the moments between those actions:

1. **set the scene:** show and describe the current location, who is there, what’s nearby, and the relevant time or session day. 
2. **surface relevant context:** bring up linked npcs, places, open situations, clues, and facts that matter to the current scene—without making the gm search for each one.
3. **track npc knowledge and attitudes:**. show who knows a fact, and an npc’s attitude toward the party or a particular pc.
4. **keep track of moving parts:** time, supplies, health, show item holders, npc locations, situation clocks, and unresolved threads. make it easy to update them as play unfolds.
5. **improvisation aids:** when preparation runs out, offers a name, a few traits, or a quick description from the world’s existing material. snorri’s design plans offline npc improvisation for a later milestone.
6. **capture details:** record a brief interaction, a player quote, a clue the gm wants to revisit, or an unresolved question.
7. **correct mistakes safely:** let the gm retract a mistaken log entry and record a correction without losing the original history.
8. **usability enhancements:** make actions quick to enter. support fuzzy names, aliases, completion, and clear prompts for missing information so the gm can keep attention on the table.
