const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "POST, OPTIONS",
  "access-control-allow-headers": "content-type",
  "access-control-max-age": "86400",
};

const reply = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { ...CORS, "content-type": "application/json" } });

const clean = (value, max) =>
  typeof value === "string" ? value.replace(/\s+/g, " ").trim().slice(0, max).replace(/@/g, "@\u200b") : "";

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    if (request.method !== "POST") return reply(405, { error: "Method not allowed" });

    let data;
    try {
      const text = await request.text();
      if (text.length > 8000) return reply(413, { error: "Too long" });
      data = JSON.parse(text);
    } catch {
      return reply(400, { error: "Invalid request" });
    }

    if (typeof data.website === "string" && data.website !== "") return reply(200, { ok: true });

    const stadium = clean(data.stadium, 100);
    if (!stadium) return reply(400, { error: "Please enter the stadium name." });
    const team = clean(data.team, 100);
    const location = clean(data.location, 100);
    const note = typeof data.note === "string" ? data.note.trim().slice(0, 1000).replace(/@/g, "@\u200b") : "";

    const body = [
      `**Stadium:** ${stadium}`,
      team && `**Team or league:** ${team}`,
      location && `**Location:** ${location}`,
      note && `\n${note}`,
    ].filter(Boolean).join("\n");

    const res = await fetch(`https://api.github.com/repos/${env.REPO}/issues`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${env.GITHUB_TOKEN}`,
        accept: "application/vnd.github+json",
        "content-type": "application/json",
        "user-agent": "stadium-ornaments-suggest",
        "x-github-api-version": "2022-11-28",
      },
      body: JSON.stringify({ title: `Stadium suggestion: ${stadium}`, body }),
    });
    if (!res.ok) {
      console.error("issue create failed", res.status, await res.text());
      return reply(502, { error: "Something went wrong. Please try again later." });
    }
    return reply(200, { ok: true });
  },
};
