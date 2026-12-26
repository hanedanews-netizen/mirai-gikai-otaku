export default {
  outputFileTracingRoot: process.cwd(),
  basePath: process.env.BASE_PATH ?? "/gikai",
  output: "export",
  trailingSlash: true,
  experimental: { cpus: 2, externalDir: true },
};
