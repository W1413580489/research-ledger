// Run the actual embedded JS with an in-memory host and a minimal DOM, no browser packages.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const {html, notes} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const tick = () => new Promise(resolve => setImmediate(resolve));

function element(classes = "") {
  const fields = new Map();
  const names = new Set(classes.split(" "));
  return {
    value: "", children: [], style: {}, blur() {}, focus() {},
    setAttribute(k,v) { this[k]=v; },
    querySelector(k) { if (!fields.has(k)) fields.set(k,element()); return fields.get(k); },
    querySelectorAll() { return [...fields.values()]; },
    appendChild(el) { this.children.push(el); },
    replaceChildren() { this.children = []; },
    set innerHTML(value) { this.replaceChildren(); },
    classList: {
      add: name => names.add(name), remove: name => names.delete(name),
      contains: name => names.has(name),
      toggle(name, on) { if (on) names.add(name); else names.delete(name); }
    }
  };
}

async function run(version, caps, failure, canReview = false) {
  const dom = {};
  for (const [, id, cls] of html.matchAll(/id="([^"]+)"(?: class="([^"]+)")?/g)) {
    dom[id] = element(cls);
  }
  const calls = [];
  const buckets = [
    {id:"unclassified", label:"未分类", default_capture:true, system:true, note_count:1},
    {id:"paper", label:"论文素材", note_count:1}
  ];
  const proposals = [{proposal_id:"example",proposal_revision:2,content_sha256:"abc",payload:{summary:"Check"}}];
  const root = element();
  let receive;
  const parent = {postMessage(msg) {
    calls.push(msg);
    if (!msg.id) return;
    const result = msg.method === "ui/initialize"
      ? {protocolVersion:version, hostCapabilities:caps, hostContext:{theme:"light"}}
      : msg.params.name === "approve_proposal" ? {isError:true,content:[{text:"403 Forbidden"}]}
      : {structuredContent:{buckets, notes:[], proposals, can_review:canReview, bucket:msg.params.arguments.bucket || "unclassified"}};
    queueMicrotask(() => receive({source:parent, data:{jsonrpc:"2.0", id:msg.id, result}}));
  }};
  vm.runInNewContext(script, {
    window:{parent, addEventListener(type, cb) { if (type === "message") receive = cb; }},
    document:{getElementById:id => dom[id], documentElement:root, createElement:() => element()},
    setTimeout(fn, ms) { return setTimeout(fn, ms).unref(); }, clearTimeout
  });
  await tick();
  assert.equal(calls[0].method, "ui/initialize");
  assert.equal(calls[0].params.protocolVersion, "2026-01-26");
  const tools = name => calls.filter(m => m.method === "tools/call" && m.params.name === name);
  if (failure) {
    assert.ok(!calls.some(m => m.method === "tools/call"));
    assert.match((notes ? dom.captureBanner : dom.statusBanner).textContent, failure);
    return;
  }
  assert.equal(calls[1].method, "ui/notifications/initialized");
  assert.equal(calls[2].params.name, notes ? "note_manage_buckets" : "list_pending_proposals");
  assert.equal(root["data-theme"],"light");
  if (!notes) {
    const card = dom.cards.children[0];
    assert.equal(card.querySelector(".summary").textContent,"Check");
    if (!canReview) {
      assert.equal(card.querySelector(".actions").hidden,true);
      assert.match(dom.reviewMode.textContent,/仅供查看/);
      return;
    }
    card.querySelector(".btn-edit").onclick();
    const input = card.querySelector(".editor").querySelector("textarea");
    input.value = "null";
    await card.querySelector(".confirm-edit").onclick();
    assert.equal(tools("approve_proposal").length,0);
    input.value = '{"summary":"edited"}';
    await card.querySelector(".confirm-edit").onclick();
    const args = tools("approve_proposal")[0].params.arguments;
    assert.equal(args.expected_content_sha256,"abc");
    assert.equal(args.edited_payload.summary,"edited");
    assert.match(dom.statusBanner.textContent,/403/);
    assert.equal(card.querySelector(".editor").hidden,false);
    assert.equal(input.value,'{"summary":"edited"}');
    return;
  }
  assert.equal(dom.saveNoteBtn.disabled, false);
  dom.captureBucketChips.children[0].onclick();
  dom.excerptInput.value = "first";
  await dom.saveNoteBtn.onclick();
  assert.equal(tools("note_capture")[0].params.arguments.bucket, "paper");
  dom.excerptInput.value = "second";
  await dom.saveNoteBtn.onclick();
  assert.ok(!("bucket" in tools("note_capture")[1].params.arguments));
  dom.captureBucketChips.children[0].onclick();
  dom.captureBucketChips.children[0].onclick();
  dom.excerptInput.value = "cancelled";
  await dom.saveNoteBtn.onclick();
  assert.ok(!("bucket" in tools("note_capture")[2].params.arguments));
  await dom.goViewBtn.onclick();
  assert.equal(tools("note_pull").length, 0);
  dom.bucketCardsGrid.children[0].onclick();
  await tick();
  assert.equal(tools("note_pull")[0].params.arguments.bucket, "unclassified");
  await dom.viewBackBtn.onclick();
  dom.searchInput.value = "needle";
  dom.searchInput.onkeydown({key:"Enter"});
  await tick();
  assert.equal(tools("note_pull")[1].params.arguments.query, "needle");
  assert.equal(tools("note_pull").length, 2);
}

(async () => {
  await run("2026-01-26", {serverTools:{}});
  if (!notes) await run("2026-01-26", {serverTools:{}}, null, true);
  await run("unknown", {serverTools:{}}, /version/);
  await run("2026-01-26", {}, /serverTools/);
})().catch(err => { console.error(err); process.exitCode = 1; });
