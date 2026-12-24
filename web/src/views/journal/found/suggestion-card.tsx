import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import look from "../look.module.css";
import { Card, type CardProps } from "./card.tsx";
import { type Suggestion, useAnswerSuggestion } from "./data.ts";
import styles from "./found.module.css";

export function SuggestionCard({ suggestion, ...props }: CardProps & { suggestion: Suggestion }) {
  const { name, entry_id, status } = suggestion;
  const answering = useAnswerSuggestion(suggestion);
  return (
    <Card
      {...props}
      title={name}
      entryId={entry_id}
      state={status}
      about={<p className={look.quiet}>Suggested category</p>}
    >
      <div className={styles.buttons}>
        <Button
          look="main"
          busy={answering.busy}
          onClick={() => {
            answering.save("accept");
          }}
        >
          Add category
        </Button>
        <Button
          busy={answering.busy}
          onClick={() => {
            answering.save("dismiss");
          }}
        >
          Dismiss
        </Button>
      </div>
      <Failure of={answering.failure} />
    </Card>
  );
}
