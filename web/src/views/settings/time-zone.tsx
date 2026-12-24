import { useState } from "react";

import { reasonsByField } from "../../shared/api/failure.ts";
import { ChoiceField } from "../../shared/fields.tsx";
import { Form } from "../../shared/form.tsx";
import { useSay } from "../../shared/messages.tsx";
import styles from "./settings.module.css";
import { useChangeSettings } from "./use-change-settings.ts";

export function TimeZone({ current }: { current: string }) {
  const [picked, setPicked] = useState<string>();
  const say = useSay();
  const changing = useChangeSettings(
    (timezone: string) => ({ timezone }),
    (sent) => {
      setPicked((now) => (now === sent ? undefined : now));
      say("Time zone saved");
    },
  );
  const { reasons, rest } = reasonsByField(changing.failure, ["timezone"]);
  const timezone = picked ?? current;
  return (
    <>
      <p className={styles.about}>
        Every time is shown in this zone, wherever you are. Changing it moves no block, reminder or
        commitment: each stays at the same moment. Only planning hours, the deadlines of repeating
        tasks, and imported events that name no time zone keep to the new clock.
      </p>
      <Form
        action="Save time zone"
        saving={{ busy: changing.busy, failure: rest }}
        onSubmit={() => {
          if (picked === undefined) say("Nothing has changed");
          else changing.save(picked);
        }}
      >
        <ChoiceField
          label="Time zone"
          value={timezone}
          onChange={setPicked}
          choices={choicesWith(current)}
          problem={reasons.timezone}
        />
      </Form>
    </>
  );
}

/** What cities are called now, where a browser still lists the old name. */
const RENAMED: Partial<Record<string, string>> = {
  "Africa/Asmera": "Africa/Asmara",
  "America/Godthab": "America/Nuuk",
  "Asia/Calcutta": "Asia/Kolkata",
  "Asia/Katmandu": "Asia/Kathmandu",
  "Asia/Rangoon": "Asia/Yangon",
  "Asia/Saigon": "Asia/Ho_Chi_Minh",
  "Atlantic/Faeroe": "Atlantic/Faroe",
  "Europe/Kiev": "Europe/Kyiv",
};

const KNOWN = ["UTC", ...Intl.supportedValuesOf("timeZone").map((zone) => RENAMED[zone] ?? zone)];

/** By city, so that typing its first letters finds it. A browser can lack the current one. */
function choicesWith(current: string) {
  return [...new Set([current, ...KNOWN])]
    .map((value) => ({ value, name: cityFirst(value) }))
    .sort((a, b) => a.name.localeCompare(b.name, "en"));
}

/** Such as "Buenos Aires (America/Argentina)". */
function cityFirst(zone: string): string {
  const words = zone.replaceAll("_", " ");
  const slash = words.lastIndexOf("/");
  return slash < 0 ? words : `${words.slice(slash + 1)} (${words.slice(0, slash)})`;
}
