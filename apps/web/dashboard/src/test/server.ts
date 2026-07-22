import { setupServer } from "msw/node";

/** Shared MSW server; individual tests register handlers via server.use(). */
export const server = setupServer();
