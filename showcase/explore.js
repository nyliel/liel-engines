const guides = {
  research: ["Objective → evidence ledger → claim verdict", "Compare a claim with passages you supply. Here, verified means the words and numbers passed heuristic checks. The engine cannot authenticate the catalogue."],
  design: ["Project profile → layer selection → CSS and media tokens", "Select the rules for one output. Change the sample profile and rebuild to see the same palette in the website and the bulletin."],
  media: ["Caption → editorial and contrast checks → review draft", "Screen a post for duplicate tags, unsupported promises, link formatting and readability. No social account is connected."],
  discovery: ["HTML → document parser → prioritised findings", "Inspect an HTML snapshot for missing page metadata and image descriptions. The example assumes a successful response and makes no network request."]
};
const buttons = document.querySelectorAll("button");
function show(button) {
  const key = button.textContent.toLowerCase();
  const [flow, summary] = guides[key];
  buttons.forEach(item => item.setAttribute("aria-pressed", String(item === button)));
  const description = document.querySelector("#description");
  const heading = document.createElement("h3");
  heading.textContent = flow;
  const link = document.createElement("a");
  link.href = "https://github.com/nyliel/liel-engines/tree/main/engines/" + key;
  link.textContent = button.textContent + " guide and source ↗";
  description.replaceChildren(heading, summary, " ", link);
  document.querySelectorAll(".panes pre").forEach((pane, i) => {
    pane.textContent = JSON.stringify(cases[key][i ? "output" : "input"], null, 2);
    pane.scrollTop = 0;
  });
}
buttons.forEach(button => button.addEventListener("click", () => show(button)));
show(buttons[0]);
