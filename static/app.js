const form = document.querySelector("#render-form");
const button = document.querySelector("#generate");
const stage = document.querySelector("#stage-content");
const results = document.querySelector("#result-area");
const downloadMeter = document.querySelector("#download-meter");
const imageInput = document.querySelector("#image");
const jobLink = document.querySelector("#job-link");
const copyJob = document.querySelector("#copy-job");
const engineLogs = document.querySelector("#engine-logs");
const logOutput = document.querySelector("#log-output");
const modelSelect = document.querySelector("#model");
const framesSelect = document.querySelector("#frames");
let previewUrl;

function showBackend(model) {
  const remote = model === "ltx-2.3-a100";
  const selectedFrames = framesSelect.value;
  framesSelect.querySelectorAll("[data-a100-length]").forEach((option) => option.remove());
  if (remote) {
    for (const [seconds, frames] of [[5, 121], [6, 145], [8, 193], [10, 241]]) {
      const option = document.createElement("option");
      option.value = frames;
      option.textContent = `${seconds} sec · ${frames} frames / experimental`;
      option.dataset.a100Length = "";
      framesSelect.append(option);
    }
  }
  framesSelect.value = !remote && Number(selectedFrames) > 97 ? "97" : selectedFrames;
  document.querySelector("#length-hint").textContent = remote
    ? "A100: up to 10 seconds at 24 FPS (experimental). Longer shots use more memory and time; a newly started worker is required above 4 seconds."
    : "Mac q4/q8: up to 4 seconds per shot. Use the Cut Room to join finished clips.";
  document.querySelector("#backend-label").textContent =
    remote ? "24 FPS / A100" : "24 FPS / LOCAL";
  document.querySelector("#privacy-label").textContent =
    remote ? "ELEMENT AI · REMOTE VIDEO" : "ON YOUR MAC · PRIVATE BY DESIGN";
  document.querySelector("#network-label").textContent =
    remote ? "ELEMENT AI VIDEO" : "NO CLOUD UPLOADS";
  document.querySelector("#runtime-label").textContent =
    remote ? "CUDA / A100" : "MLX / METAL";
  document.querySelector("#files-label").textContent =
    remote ? "PROMPT + IMAGE SENT" : "YOUR FILES STAY HERE";
  const engine = document.querySelector("#engine-link");
  engine.href = remote
    ? "https://huggingface.co/diffusers/LTX-2.3-Diffusers"
    : "https://github.com/dgrauet/ltx-2-mlx";
  engine.textContent = remote ? "CUDA Engine ↗" : "Engine ↗";
}
modelSelect.addEventListener("change", () => showBackend(modelSelect.value));
showBackend(modelSelect.value);

document.querySelector("#sample-shot").addEventListener("click", () => {
  const selectedModel = modelSelect.value;
  form.reset();
  modelSelect.value = selectedModel;
  imageInput.dispatchEvent(new Event("change"));
  document.querySelector("#voice").dispatchEvent(new Event("change"));
  document.querySelector("#prompt").value = "A red fox pauses in a meadow at dusk. The grass sways gently as the camera slowly moves closer. Warm golden backlight, natural motion.";
  document.querySelector("#negative_prompt").value = "blurry, flicker, watermark, text";
  showBackend(selectedModel);
  document.querySelector("#frames").value = "25";
  document.querySelector("#width").value = "512";
  document.querySelector("#height").value = "320";
  document.querySelector("#seed").value = "5";
  document.querySelector("#guidance").value = "3";
  document.querySelector("#guidance-value").textContent = "3.0";
  document.querySelector("#prompt").focus();
});

document.querySelector("#guidance").addEventListener("input", (event) => {
  document.querySelector("#guidance-value").textContent = Number(event.target.value).toFixed(1);
});

imageInput.addEventListener("change", () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const file = imageInput.files[0];
  document.querySelector("#image-label").firstChild.textContent = file ? file.name : "Add an image ";
  const thumb = document.querySelector("#image-preview");
  if (file) {
    previewUrl = URL.createObjectURL(file);
    thumb.style.backgroundImage = `url("${previewUrl}")`;
    thumb.classList.add("has-image");
  } else {
    thumb.style.backgroundImage = "";
    thumb.classList.remove("has-image");
  }
});

document.querySelector("#voice").addEventListener("change", (event) => {
  const file = event.target.files[0];
  document.querySelector("#voice-label").firstChild.textContent = file ? file.name : "Add a voice clip ";
});

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function showJob(id) {
  document.querySelector("#job-id").textContent = id;
  const url = new URL("/", location.origin);
  url.searchParams.set("job", id);
  document.querySelector("#job-url").href = url.href;
  jobLink.hidden = false;
  copyJob.textContent = "Copy link";
}

copyJob.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(document.querySelector("#job-url").href);
    copyJob.textContent = "Copied!";
  } catch {
    copyJob.textContent = "Copy from address bar";
  }
});

function showDownload(download) {
  downloadMeter.hidden = !download;
  if (!download) return;
  for (const [type, estimated] of [["video", download.video_estimated_bytes], ["text", download.text_estimated_bytes]]) {
    const cached = download[`${type}_cached_bytes`];
    document.querySelector(`#${type}-size`).textContent =
      `${(cached / 1e9).toFixed(1)} / ~${(estimated / 1e9).toFixed(1)} GB`;
    document.querySelector(`#${type}-progress`).value = Math.min(100, cached / estimated * 100);
  }
}

function showLogs(job) {
  engineLogs.hidden = false;
  const atBottom = logOutput.scrollTop + logOutput.clientHeight >= logOutput.scrollHeight - 24;
  const lines = Array.isArray(job.logs)
    ? job.logs.join("\n") || "Waiting for engine output..."
    : "This job started before live logging was enabled. The current stage is shown above.";
  if (logOutput.textContent !== lines) {
    logOutput.textContent = lines;
    if (atBottom) logOutput.scrollTop = logOutput.scrollHeight;
  }
}

async function poll(id) {
  while (true) {
    const response = await fetch(`/api/jobs/${id}`);
    if (!response.ok) throw new Error("Couldn't read render status.");
    const job = await response.json();
    showBackend(job.model);
    results.textContent = `${job.status.toUpperCase()} / ${job.stage}`;
    showLogs(job);
    showDownload(job.download);
    if (job.status === "failed") throw new Error(job.error || "Generation failed.");
    if (job.status === "complete") {
      stage.replaceChildren();
      const player = document.createElement("video");
      player.controls = true;
      player.playsInline = true;
      player.src = job.video;
      stage.append(player);
      const download = document.createElement("a");
      download.href = job.video;
      download.textContent = job.lip_sync ? "Download lip-synced video ↗" : "Download video ↗";
      download.className = "download-link";
      results.replaceChildren(download);
      const stitch = document.createElement("a");
      stitch.href = `/stitch?add=${id}`;
      stitch.textContent = "Add to cut room ↗";
      stitch.className = "download-link";
      results.append(stitch);
      if (job.audio) {
        const audio = document.createElement("a");
        audio.href = job.audio;
        audio.textContent = "Download voice WAV ↗";
        audio.className = "download-link";
        results.append(audio);
      }
      return;
    }
    await sleep(2000);
  }
}

const savedJob = new URLSearchParams(location.search).get("job") || localStorage.getItem("frameforge-job");
if (savedJob) {
  showJob(savedJob);
  results.textContent = "RECONNECTING / Looking up your render";
  poll(savedJob).catch((error) => {
    results.textContent = `ERROR / ${error.message}`;
    results.classList.add("error");
    localStorage.removeItem("frameforge-job");
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  if (!imageInput.files.length) data.delete("image");
  if (!document.querySelector("#voice").files.length) data.delete("voice");
  button.disabled = true;
  results.classList.remove("error");
  button.querySelector("span").textContent = "Working on your scene…";
  stage.innerHTML = '<div class="aperture working">✳</div><span class="standby">LIGHTS. CAMERA.<br>GENERATING.</span><small>This can take a while on a laptop.</small>';
  results.textContent = "SUBMITTING / Preparing your render";
  try {
    const response = await fetch("/api/jobs", { method: "POST", body: data });
    const job = await response.json();
    if (!response.ok) throw new Error(typeof job.detail === "string" ? job.detail : "Check your inputs.");
    localStorage.setItem("frameforge-job", job.id);
    history.replaceState(null, "", `?job=${job.id}`);
    showJob(job.id);
    await poll(job.id);
  } catch (error) {
    results.textContent = `ERROR / ${error.message}`;
    results.classList.add("error");
    stage.innerHTML = '<div class="aperture">✳</div><span class="standby">TAKE TWO?</span><small>Adjust your settings and try again.</small>';
  } finally {
    localStorage.removeItem("frameforge-job");
    button.disabled = false;
    button.querySelector("span").textContent = "Generate my scene";
  }
});
