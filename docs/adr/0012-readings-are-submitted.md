# Readings of entries are submitted, and what makes them is left open

A language model is meant to find the **Actions** and **Categories** in an **Entry** later, but which model, where it runs and what starts it are not decided. So a **Reading** works like a **Day plan** (ADR 0007): the structure exists, with an empty slot where the reading goes.

- `GET /entries/{id}/reading/inputs` gives everything needed to read an entry.
- `PUT /entries/{id}/reading` takes the whole reading, checks it and saves it. A model can use it as a tool call; so can any other client.
- `POST /entries/{id}/read` calls the code plugged into the slot (`entry_reader` in `gateway.app.create_app`) with those inputs, and submits the reading it returns, checked the same way. The slot is empty, so for now this answers 503. If that code fails, or its reading is refused, nothing changes.

The checks do not trust the caller, plugged in or not. A reading says which version of the text it read, and one of older text is refused. Its categories are on the owner's list, its new ones aren't, and each action's sentence is in the entry word for word. Every problem is reported at once and nothing is saved.

Reading again must not undo what the owner did, although a model may word the same thing differently each time:

- Only suggestions that a reading made and the owner hasn't answered are replaced. Actions added by hand stay.
- A sentence is settled once an action of it was answered, added without asking, or added by hand. A later reading adds nothing for that sentence, and the answer lists the actions it left out. The sentence's other actions go on waiting. Two quotes are of the same sentence if they share a word of the text, whatever their capitals, spacing and punctuation, because a model may quote more or less of it.
- Once the owner sets an entry's categories, or accepts a suggested one, readings leave its categories as they are.

Each action says whether to add it now or ask first. One added now goes through the same steps as one the owner confirms, and any confirmed action can be undone, which counts as dismissing it. The setting `always_ask` makes every action wait. It is kept in the `journal` schema, so it is read in the transaction that saves the reading.

## Considered Options

- **Compare actions by their title or details**: a dismissed action would come back as soon as it was worded differently.
- **Remember each category the owner added or took out, and let readings change the others**: finer, but an entry would then hold categories the owner's last choice left out.
- **Keep every reading as a version, like day plans**: nothing needs an old one, and undoing is per action.

## Consequences

- A new action in a settled sentence isn't found until the sentence changes. Rewriting it also lets a dismissed action be suggested again.
- A category suggestion is dismissed for its entry only: another entry can suggest the same name.
- An action's task or reminder is made after the reading is saved, because it is in another schema. If that is cut short, sending the same reading again, or confirming the action, finishes it.
- Still open: the model, its provider, where it runs, what it is told, when reading happens, and how it is judged whether an action is added now or asks first. Nothing calls the slot on a timer.
