import { Link } from "react-router";

import { Button } from "../shared/button.tsx";
import { Page } from "../shared/page.tsx";

export function UnknownPage() {
  return (
    <Page title="Page not found">
      <p>
        There is nothing at this address. <Link to="/">Open the first page</Link>
      </p>
    </Page>
  );
}

export function BrokenPage() {
  return (
    <Page title="This page stopped working">
      <p>What you saved is safe. Load the page again, or open another one.</p>
      <Button
        onClick={() => {
          window.location.reload();
        }}
      >
        Load again
      </Button>
    </Page>
  );
}
