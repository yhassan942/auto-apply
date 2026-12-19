// The jobs page's live parts: what is running, read from /progress every two seconds, and the checks before a button sends.
(() => {
  const $ = (id) => document.getElementById(id);
  const dry = $("run").dataset.dry === "yes";
  const picked = () => document.querySelectorAll('input[name="job"]:checked').length;

  $("pick-all")?.addEventListener("change", (event) => {
    document.querySelectorAll('input[name="job"]').forEach((box) => { box.checked = event.target.checked; });
    showChoice();
  });
  document.addEventListener("change", (event) => { if (event.target.name === "job") showChoice(); });
  function showChoice() {
    const count = picked();
    $("apply").textContent = count ? `Apply to ${count} selected` : "Apply to selected";
  }

  $("apply").addEventListener("click", (event) => {
    const count = picked();
    if (!count) { event.preventDefault(); alert("Tick the jobs to apply to first."); return; }
    const how = dry ? "This is a dry run: forms are filled, nothing is sent." : "Forms are filled and really sent, with no review stop.";
    if (!confirm(`Apply to ${count} job${count === 1 ? "" : "s"}?\n\n${how}`)) event.preventDefault();
  });
  $("autopilot-form").addEventListener("submit", (event) => {
    const how = dry ? "This is a dry run: nothing is sent." : "AIHawk picks the best jobs and really sends them, with no review, until you stop it.";
    if (!confirm(`Start Autopilot?\n\n${how}`)) event.preventDefault();
  });

  let lastLog = "";
  async function poll() {
    try {
      const state = await (await fetch("/progress", { cache: "no-store" })).json();
      const running = Boolean(state.running);
      $("run-what").textContent = running ? state.what + (state.stopping ? " (stopping…)" : "") : "Nothing running";
      const counts = [];
      if (state.sent) counts.push(`${state.sent} sent`);
      if (state.unsure) counts.push(`${state.unsure} not confirmed`);
      if (state.not_sent) counts.push(`${state.not_sent} not sent`);
      if (running && state.total) counts.unshift(`${state.number} of ${state.total} started`);
      $("run-counts").textContent = counts.join(" · ");
      for (const id of ["apply", "autopilot", "find", "mail"]) $(id).disabled = running;
      $("mail-form").hidden = running && state.running === "mail";
      $("mail-done-form").hidden = !(running && state.running === "mail");
      $("autopilot-form").hidden = running && state.running === "autopilot";
      $("stop-form").hidden = !(running && state.running === "autopilot");
      $("stop").disabled = state.stopping;
      $("run-windows").replaceChildren(...state.windows.map((window) => {
        const item = document.createElement("li");
        item.textContent = `Window ${window.window}: ${window.company}, ${window.title}: ${window.doing}`;
        return item;
      }));
      const log = state.log.join("\n");
      if (log !== lastLog) {
        $("run-log").textContent = log;
        $("run-log").scrollTop = $("run-log").scrollHeight;
        if (running && !lastLog) $("run-log-box").open = true;
        lastLog = log;
      }
      $("run").classList.toggle("busy", running);
    } catch (error) {
      $("run-what").textContent = "AIHawk is not answering: is it still running?";
    }
    setTimeout(poll, 2000);
  }
  poll();
})();
