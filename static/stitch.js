const select = document.querySelector("#source-job");
const filesInput = document.querySelector("#source-files");
const timeline = document.querySelector("#cut-list");
const stitchButton = document.querySelector("#stitch-button");
const status = document.querySelector("#cut-status");
const preview = document.querySelector("#cut-preview");
const logs = document.querySelector("#cut-logs");
const logOutput = document.querySelector("#cut-log-output");
const sourceInspect = document.querySelector("#source-inspect");
const sourcePreview = document.querySelector("#source-preview");
const sourceDetails = document.querySelector("#source-details");
const outputLocation = document.querySelector("#cut-output");
const clips = [];
let saved = [];

function describeClip(clip) {
  const kind = clip.model === "stitched" ? "Finished cut"
    : clip.model === "ltx-2.3-a100" ? "A100 shot" : "Mac shot";
  const duration = clip.duration == null ? "duration unknown" : `${clip.duration.toFixed(1)} s`;
  return `${kind} · ${duration} · #${clip.id.slice(0, 8)}`;
}

function renderTimeline() {
  timeline.replaceChildren();
  clips.forEach((clip, index) => {
    const row = document.createElement("li");
    row.className = "cut-item";
    const label = document.createElement("span");
    label.className = "cut-item-name";
    label.textContent = clip.type === "job"
      ? describeClip(clip)
      : `FILE / ${clip.file.name}`;
    row.append(label);
    for (const [symbol, name, delta] of [["↑", "Move up", -1], ["↓", "Move down", 1]]) {
      const action = document.createElement("button");
      action.type = "button";
      action.textContent = symbol;
      action.setAttribute("aria-label", `${name}: ${label.textContent}`);
      action.disabled = index + delta < 0 || index + delta >= clips.length;
      action.addEventListener("click", () => {
        [clips[index], clips[index + delta]] = [clips[index + delta], clips[index]];
        renderTimeline();
      });
      row.append(action);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove: ${label.textContent}`);
    remove.addEventListener("click", () => {
      clips.splice(index, 1);
      renderTimeline();
    });
    row.append(remove);
    timeline.append(row);
  });
  if (!clips.length) {
    const empty = document.createElement("li");
    empty.className = "cut-empty";
    empty.textContent = "Your timeline is empty. Add at least two shots.";
    timeline.append(empty);
  }
  stitchButton.disabled = clips.length < 2;
}

async function loadSaved() {
  try {
    const response = await fetch("/api/clips");
    if (!response.ok) throw new Error("Could not load saved shots.");
    saved = await response.json();
    select.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = saved.length ? "Choose a finished shot" : "No finished shots here yet";
    select.append(placeholder);
    saved.forEach((clip) => {
      const option = document.createElement("option");
      option.value = clip.id;
      option.textContent = describeClip(clip);
      select.append(option);
    });
    const fromStudio = new URLSearchParams(location.search).get("add");
    const clip = saved.find((item) => item.id === fromStudio);
    if (clip) {
      clips.push({type: "job", ...clip});
      select.value = clip.id;
      select.dispatchEvent(new Event("change"));
      renderTimeline();
    }
  } catch (error) {
    status.textContent = `ERROR / ${error.message}`;
  }
}

select.addEventListener("change", () => {
  const clip = saved.find((item) => item.id === select.value);
  sourceInspect.hidden = !clip;
  if (!clip) {
    sourcePreview.removeAttribute("src");
    sourcePreview.load();
    return;
  }
  sourcePreview.src = clip.video;
  sourceDetails.textContent = `${describeClip(clip)} · Saved at ${clip.path || "this studio's .data directory"}`;
});

document.querySelector("#add-job").addEventListener("click", () => {
  const clip = saved.find((item) => item.id === select.value);
  if (clip) {
    clips.push({type: "job", ...clip});
    renderTimeline();
  }
});

filesInput.addEventListener("change", () => {
  for (const file of filesInput.files) clips.push({type: "upload", file});
  filesInput.value = "";
  renderTimeline();
});

async function pollCut(id) {
  while (true) {
    const response = await fetch(`/api/jobs/${id}`);
    if (!response.ok) throw new Error("Could not read the cut status.");
    const job = await response.json();
    status.textContent = `${job.status.toUpperCase()} / ${job.stage}`;
    logs.hidden = false;
    logOutput.textContent = (job.logs || []).join("\n") || "Waiting for FFmpeg output...";
    if (job.status === "failed") throw new Error(job.error || "Stitch failed.");
    if (job.status === "complete") {
      const player = document.createElement("video");
      player.src = job.video;
      player.controls = true;
      player.playsInline = true;
      preview.replaceChildren(player);
      document.querySelector("#cut-output-path").textContent = job.output_path || "this studio's .data directory";
      outputLocation.hidden = false;
      const download = document.createElement("a");
      download.href = job.video;
      download.textContent = "Download your film ↗";
      download.className = "download-link";
      status.replaceChildren(download);
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
}

function showCut(id) {
  document.querySelector("#cut-id").textContent = id;
  document.querySelector("#cut-url").href = `/stitch?stitch=${id}`;
  document.querySelector("#cut-job").hidden = false;
}

stitchButton.addEventListener("click", async () => {
  const data = new FormData();
  const uploads = clips.filter((clip) => clip.type === "upload");
  const order = clips.map((clip) => clip.type === "job"
    ? {job: clip.id} : {upload: uploads.indexOf(clip)});
  data.set("clips", JSON.stringify(order));
  uploads.forEach((clip) => data.append("files", clip.file));
  stitchButton.disabled = true;
  outputLocation.hidden = true;
  status.classList.remove("error");
  status.textContent = "SUBMITTING / Uploading clips to the local studio";
  try {
    const response = await fetch("/api/stitches", {method: "POST", body: data});
    const job = await response.json();
    if (!response.ok) throw new Error(job.detail || "Could not stitch these clips.");
    history.replaceState(null, "", `?stitch=${job.id}`);
    showCut(job.id);
    await pollCut(job.id);
  } catch (error) {
    status.textContent = `ERROR / ${error.message}`;
    status.classList.add("error");
  } finally {
    stitchButton.disabled = clips.length < 2;
  }
});

const existingCut = new URLSearchParams(location.search).get("stitch");
if (existingCut) {
  showCut(existingCut);
  pollCut(existingCut).catch((error) => {
    status.textContent = `ERROR / ${error.message}`;
    status.classList.add("error");
  });
}
loadSaved();
