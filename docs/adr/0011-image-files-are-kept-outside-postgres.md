# Image files are kept outside Postgres

The content of an **Image** is a file in a folder, reached only through `ImageFiles` in `libs/journal`, which S3 will fill when the assistant is hosted. Its details are a row in the `journal` schema, so ADR 0002 holds for everything except the content itself.

The two can't be saved together. An image exists once its row does, so the file is saved before the row and deleted after the row is marked. A crash between them can leave a file nobody sees, never an image without a file.

## Considered Options

- **Keep the content in Postgres**: one transaction covers both, but photos would soon be most of the database and of every backup, and RDS storage costs several times what S3 does.
- **Save the row first, as "uploading"**: no unseen files, but every reader has to know about images that aren't there yet.

## Consequences

- A backup needs the images folder as well as the database.
- Removing an image deletes its file. Deleting an entry only marks it, so its files stay, unserved, as its text does.
- An upload sent without an id and cut short by a crash leaves its file behind. Nothing cleans these up yet; a file without a row can be told by its name, which is the image's id.
- The file is saved while the owner's change counter is locked. That is quick in a folder; look at it again with S3.
