---
id: situation.smuggling
type: situation
name: the smuggling
status: canon
scale: side
conclusions:
  - bram-smuggles
  - watch-paid-off
actors:
  - actor: npc.bram-aleson
    goal: keep the cellar stocked and the watch quiet
  - actor: faction.the-watch
    goal: look away at the harbour
hooks:
  - a barrel comes ashore marked with a brand no one claims
  - the barman pays for his ale in coins no one mints
clues:
  - text: scratches on the cellar door, fresh wax in the groove
    conclusion: bram-smuggles
    found_at: location.tarred-barrel
  - text: a ledger page with false names and true tide times
    conclusion: bram-smuggles
    found_at: location.harbour
  - text: bram counts coins twice before paying
    conclusion: bram-smuggles
    found_at: location.mill
  - text: the watch boat idles when bram's cart comes through
    conclusion: watch-paid-off
    found_at: location.harbour
  - text: a watchman's coat dried at the mill, off duty
    conclusion: watch-paid-off
    found_at: location.mill
  - text: greta's ledger notes a boat that never docked
    conclusion: watch-paid-off
    found_at: location.tarred-barrel
clock:
  - more barrels come ashore, unmarked
  - the watch boat idles longer at the quay
  - a rival crew notices the quiet water
resolutions:
  - the party turns bram in and takes the reward
  - the party takes bram's side against the watch
---
barrels move at night. the question is who is paying for the quiet.
