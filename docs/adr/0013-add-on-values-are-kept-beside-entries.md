# Add-on values are kept beside entries, in one table

An **Add-on** gives **Entries** extra fields and a way to sort. It is code in `libs/journal` that only describes its fields and how they rank; it gets no database session. `AddOnStore` keeps every value as JSON in one `journal.add_on_values` table, one row for each entry and add-on, and checks it against that add-on's fields when it is saved. So an add-on can't write another's values or change the entry, and a new one needs no migration and no new endpoint.

A value has a change number of its own, and setting it leaves the entry's alone. Turning an add-on off only records that it is off: its values are left out of answers, sorting and new tasks until it is on again.

## Considered Options

- **A table and endpoints for each add-on**: the database would check the types, but each add-on would bring a migration and its own code for saving, hiding and sorting, where a mistake could reach the entry.
- **Columns on the entry**: the simplest to sort, but every add-on would then change the entry.

## Consequences

- A change to an add-on's fields has to keep reading the values already saved, or come with a migration that rewrites them.
- An add-on's name is saved with its values, so it can't be renamed without a migration.
- A phone that syncs must ask for changed values as well as changed entries.
