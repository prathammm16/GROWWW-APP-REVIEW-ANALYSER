/**
 * Google Docs MCP server (Phase 5 — local stub; production uses Railway).
 * Appends weekly pulse sections and returns heading deep links.
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";

const server = new Server(
  {
    name: "google-docs-mcp",
    version: "0.1.0",
  },
  {
    capabilities: {
      tools: {},
    },
  }
);

server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: [
    {
      name: "docs_get_or_create_pulse_doc",
      description: "Return document_id for the configured pulse Doc title",
      inputSchema: {
        type: "object",
        properties: {},
      },
    },
    {
      name: "docs_append_pulse_section",
      description: "Append a weekly section as plain text; idempotent by idempotency_key",
      inputSchema: {
        type: "object",
        properties: {
          idempotency_key: { type: "string" },
          section_heading: { type: "string" },
          doc_content: { type: "string", description: "Plain text section body to append" },
        },
        required: ["idempotency_key", "section_heading", "doc_content"],
      },
    },
    {
      name: "docs_get_section_link",
      description: "Return shareable URL with heading fragment",
      inputSchema: {
        type: "object",
        properties: {
          document_id: { type: "string" },
          section_heading: { type: "string" },
        },
        required: ["document_id", "section_heading"],
      },
    },
  ],
}));

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name } = request.params;

  return {
    content: [
      {
        type: "text",
        text: JSON.stringify({
          error: "not_implemented",
          tool: name,
          message: "Google Docs MCP tools are scaffolded locally; production delivery is Phase 5 via Railway.",
        }),
      },
    ],
    isError: true,
  };
});

async function main(): Promise<void> {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
