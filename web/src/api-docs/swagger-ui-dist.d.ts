declare module "swagger-ui-dist/swagger-ui-es-bundle.js" {
  interface Request {
    headers: Record<string, string>;
  }
  export default function swagger(options: {
    url: string;
    dom_id: string;
    requestInterceptor: (request: Request) => Request;
  }): void;
}
