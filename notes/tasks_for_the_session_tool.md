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
Beyond lookup, dice, and logging, a GM aid can help with the moments between those actions:
1. Orient the scene. Show the current location, who is there, what’s nearby, and the relevant time or session day.
2. Surface relevant context. Bring up linked NPCs, places, open situations, clues, and facts that matter to the current scene—without making the GM search for each one.
3. Track what people know and how they feel. Show who knows a fact, and an NPC’s attitude toward the party or a particular PC.
4. Keep track of moving parts. Show item holders, NPC locations, situation clocks, and unresolved threads. Make it easy to update them as play unfolds.
5. Improvise when preparation runs out. Offer a name, a few traits, or a quick description from the world’s existing material. Snorri’s design plans offline NPC improvisation for a later milestone.
6. Capture details that aren’t state changes. Record a brief interaction, a player quote, a clue the GM wants to revisit, or an unresolved question.
7. Correct mistakes safely. Let the GM retract a mistaken log entry and record a correction without losing the original history.
8. Make actions quick to enter. Support fuzzy names, aliases, completion, and clear prompts for missing information so the GM can keep attention on the table.
