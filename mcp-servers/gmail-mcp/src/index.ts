/**
 * Gmail MCP server (Phase 6 — local stub; production uses Railway).
 * Creates drafts or sends stakeholder teaser emails with Doc links.
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";

const server = new Server(
  {
    name: "gmail-mcp",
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
      name: "gmail_create_draft",
      description: "Create a draft email; returns draft_id",
      inputSchema: {
        type: "object",
        properties: {
          idempotency_key: { type: "string" },
          subject: { type: "string" },
          html_body: { type: "string" },
          text_body: { type: "string" },
          recipients: { type: "array", items: { type: "string" } },
        },
        required: ["subject", "html_body", "text_body", "recipients"],
      },
    },
    {
      name: "gmail_send_message",
      description: "Send email; idempotent by idempotency_key",
      inputSchema: {
        type: "object",
        properties: {
          idempotency_key: { type: "string" },
          subject: { type: "string" },
          html_body: { type: "string" },
          text_body: { type: "string" },
          recipients: { type: "array", items: { type: "string" } },
        },
        required: ["idempotency_key", "subject", "html_body", "text_body", "recipients"],
      },
    },
    {
      name: "gmail_get_message",
      description: "Fetch sent message metadata for audit",
      inputSchema: {
        type: "object",
        properties: {
          message_id: { type: "string" },
        },
        required: ["message_id"],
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
          message: "Gmail MCP tools are scaffolded locally; production delivery is Phase 6 via Railway.",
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
