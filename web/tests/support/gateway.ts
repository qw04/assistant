const port = 8100;

/** Where the tests' own gateway runs, beside one that may be in use on port 8000. */
export const GATEWAY = { port, url: `http://localhost:${port.toString()}` };

export const TOKEN = "token-of-the-browser-tests";
