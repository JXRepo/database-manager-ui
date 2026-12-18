document.addEventListener('DOMContentLoaded', function() {
  const form = document.getElementById('uploadForm');
  const input = document.getElementById('file-input');
  const box = document.querySelector('.file-upload-box');
  const fileInfo = document.getElementById('file-info');
  const fileText = document.getElementById('file-text');
  const removeBtn = document.getElementById('remove-file');
  const addBtn = document.getElementById('add-files');
  const totalLabel = document.getElementById('file-total');
  const notice = document.getElementById('file-notice');
  const canEditFiles = typeof DataTransfer === 'function';
  const submitButton = document.getElementById('uploadButton');
  const submitLabel = document.getElementById('uploadButtonLabel');
  const status = document.getElementById('uploadStatus');
  const results = document.getElementById('upload-results');
  const maxFiles = Number(form.dataset.maxFiles) || 20;
  const paused = !!form.querySelector('fieldset:disabled');
  const maxFileBytes = Number(form.dataset.maxFileBytes) || Infinity;
  const maxRequestBytes = Number(form.dataset.maxRequestBytes) || Infinity;
  const sizeRejection = 'This submission is too large. Send fewer or smaller files.';
  const host = window.FairUploadHost;
  const usesJobs = !!(form.dataset.jobsUrl && host && typeof XMLHttpRequest === 'function' &&
    typeof fetch === 'function' && typeof window.crypto?.getRandomValues === 'function');
  let dragHighlightTimer = null;
  let uploading = false;
  let selectionSubmitted = false;
  let requestId = 0;
  let requestController = null;
  let fileRows = [];
  let displayedJobId = null;
  let activeSubmissionId = null;
  let elapsedTimer = null;
  let startedAt = 0;
  let lastMessage = '';
  let transferProgress = null;
  let ignoreJobUpdates = false;

  function sizeLabel(bytes) {
    if (bytes < 1024) return `${bytes} ${bytes === 1 ? 'byte' : 'bytes'}`;
    const power = bytes >= 1024 ** 2 ? 2 : 1;
    return `${Number((bytes / 1024 ** power).toFixed(2))} ${power === 2 ? 'MiB' : 'KiB'}`;
  }

  function editFiles(files) {
    if (paused || uploading || !canEditFiles) return false;
    if (files.length > maxFiles) {
      alert(`You can upload up to ${maxFiles} JSON files at once.`);
      return false;
    }
    const transfer = new DataTransfer();
    files.forEach(file => transfer.items.add(file));
    input.files = transfer.files;
    ignoreJobUpdates = true;
    updateSelectedFiles(Array.from(input.files));
    return true;
  }

  function appendFiles(list) {
    if (paused || uploading) return;
    const files = Array.from(list).filter(file => file.name.toLowerCase().endsWith('.json'));
    if (!files.length) {
      alert('Please drop JSON files only.');
      return;
    }
    if (!canEditFiles) {
      showStatus('Choose files with the file picker in this browser.');
      return;
    }
    const existing = selectionSubmitted ? [] : Array.from(input.files);
    if (!editFiles(existing.concat(files))) return;
    const excluded = list.length - files.length;
    if (excluded) notice.textContent = `Skipped ${excluded} ${excluded === 1 ? 'file' : 'files'}. Only JSON files are accepted.`;
  }

  addBtn.addEventListener('click', function() {
    if (paused || uploading || selectionSubmitted) return;
    const picker = document.createElement('input');
    picker.type = 'file';
    picker.accept = input.accept;
    picker.multiple = true;
    picker.addEventListener('change', () => {
      if (!selectionSubmitted && picker.files.length) appendFiles(picker.files);
    });
    picker.click();
  });

  function removeFile(index) {
    if (paused || uploading || selectionSubmitted) return;
    const files = Array.from(input.files);
    files.splice(index, 1);
    editFiles(files);
    const buttons = fileText.querySelectorAll('.file-remove-one');
    (buttons[Math.min(index, buttons.length - 1)] || input).focus();
  }

  function showDragHighlight() {
    if (paused || uploading) return;
    if (dragHighlightTimer) {
      window.clearTimeout(dragHighlightTimer);
    }

    box.classList.add('drag-active');
  }

  function hideDragHighlightSoon() {
    if (dragHighlightTimer) {
      window.clearTimeout(dragHighlightTimer);
    }

    dragHighlightTimer = window.setTimeout(function() {
      box.classList.remove('drag-active');
    }, 80);
  }

  function resetFileSelection() {
    input.value = '';
    fileText.innerHTML = '';
    fileInfo.style.display = 'none';
    notice.textContent = '';
    totalLabel.textContent = '';
    addBtn.hidden = true;
    removeBtn.style.display = 'none';
    box.classList.remove('active');
    fileRows = [];
    selectionSubmitted = false;
    submitButton.disabled = false;
    status.hidden = true;
    status.textContent = '';
  }

  function checkSelectionSize(files) {
    let total = 0;
    let oversized = 0;
    files.forEach(function(file, index) {
      total += file.size;
      if (file.size > maxFileBytes) {
        oversized += 1;
        if (fileRows[index]) setFileState(index, 'rejected', 'Too large');
      }
    });
    if (total > maxRequestBytes) {
      showStatus(`Choose fewer or smaller files. The combined limit is ${form.dataset.requestLimit}.`);
      return false;
    }
    if (oversized) {
      const advice = oversized === files.length
        ? 'Select smaller files or split the data into complete objects.'
        : 'Smaller files can still be checked in this submission.';
      showStatus(`Files marked Too large exceed the ${form.dataset.fileLimit} file limit. ${advice}`);
    }
    return oversized < files.length;
  }

  function updateSelectedFiles(files) {
    selectionSubmitted = false;
    submitButton.disabled = false;
    status.hidden = true;
    status.textContent = '';
    if (files.length > maxFiles) {
      resetFileSelection();
      alert(`You can upload up to ${maxFiles} JSON files at once.`);
      return;
    }

    if (files.length > 0) {
      const local = files[0] instanceof File;
      const total = local ? sizeLabel(files.reduce((sum, file) => sum + file.size, 0)) : '';
      notice.textContent = '';
      totalLabel.textContent = `${files.length} ${files.length === 1 ? 'file' : 'files'}` + (local ? ` · ${total}` : '');
      addBtn.hidden = !canEditFiles || !local || files.length >= maxFiles;
      fileText.replaceChildren();
      fileRows = [];
      files.forEach(function(file, index) {
        const row = document.createElement('span');
        row.className = 'selected-file-row';
        const fileName = document.createElement('span');
        fileName.className = 'selected-file-name';
        fileName.textContent = file.name;
        fileName.title = file.name;
        const progress = document.createElement('span');
        progress.className = 'selected-file-progress';
        const spinner = document.createElement('span');
        spinner.className = 'spinner-border spinner-border-sm selected-file-spinner';
        spinner.hidden = true;
        spinner.setAttribute('aria-hidden', 'true');
        const label = document.createElement('span');
        label.className = 'selected-file-status';
        label.textContent = usesJobs ? 'Ready' : 'Waiting';
        progress.append(spinner, label);
        row.appendChild(fileName);
        if (local) {
          const size = document.createElement('span');
          size.className = 'file-size';
          size.textContent = sizeLabel(file.size);
          row.appendChild(size);
        }
        row.appendChild(progress);
        if (canEditFiles && local) {
          const remove = document.createElement('button');
          remove.type = 'button';
          remove.textContent = '×';
          remove.className = 'file-remove-one';
          remove.setAttribute('aria-label', `Remove ${file.name}`);
          remove.addEventListener('click', () => removeFile(index));
          row.appendChild(remove);
        }
        fileText.appendChild(row);
        fileRows.push({row, spinner, label, state: 'waiting'});
      });
      fileInfo.style.display = 'flex';
      removeBtn.style.display = 'inline-flex';
      box.classList.add('active');
      if (local) submitButton.disabled = !checkSelectionSize(files);
    } else {
      resetFileSelection();
    }
  }

  input.addEventListener('change', function(e) {
    if (paused || uploading) return;
    ignoreJobUpdates = true;
    updateSelectedFiles(Array.from(e.target.files));
  });

  function setUploading(active) {
    uploading = active;
    submitButton.disabled = paused || active || selectionSubmitted;
    submitLabel.textContent = active ? 'Uploading…' : 'Upload';
    form.setAttribute('aria-busy', String(active));
    box.setAttribute('aria-disabled', String(paused || active));
    removeBtn.style.display = active || !input.files.length ? 'none' : 'inline-flex';
    if (active || selectionSubmitted) {
      addBtn.hidden = true;
      fileText.querySelectorAll('.file-remove-one').forEach(button => { button.hidden = true; });
    }
    box.classList.remove('drag-active');
  }

  function showStatus(message) {
    lastMessage = message;
    status.textContent = message;
    status.hidden = !message;
  }

  function setFileState(index, state, label) {
    const file = fileRows[index];
    file.state = state;
    file.row.dataset.state = state;
    file.label.textContent = label;
    file.spinner.hidden = !['processing', 'parsing'].includes(state);
  }

  function showUnconfirmed() {
    fileRows.forEach(function(file, index) {
      if (file.state !== 'uploaded' && file.state !== 'failed') {
        setFileState(index, 'unconfirmed', 'Unconfirmed');
      }
    });
    showStatus('The upload result could not be confirmed. Check My Data before selecting files to upload again.');
  }

  function showRejected(message) {
    fileRows.forEach(function(file, index) {
      setFileState(index, 'rejected', 'Not uploaded');
    });
    showStatus(message);
  }

  function displayReport(event) {
    const usage = document.getElementById('uploadUsage');
    if (usage && typeof event.usage === 'string') usage.textContent = event.usage || 'Unknown';
    const alert = document.createElement('div');
    const level = event.level === 'error' ? 'danger' : event.level;
    alert.className = `alert alert-${level} mb-3`;
    alert.setAttribute('role', 'status');
    const summary = document.createElement('p');
    summary.className = 'mb-0';
    summary.textContent = event.summary;
    if (results.dataset.myDataUrl && fileRows.some(file => file.state === 'uploaded')) {
      const link = document.createElement('a');
      link.href = results.dataset.myDataUrl;
      link.className = 'alert-link ms-2';
      link.textContent = 'View My Data';
      summary.appendChild(link);
    }
    alert.appendChild(summary);
    if (event.report_html) {
      const report = document.createElement('div');
      report.className = 'mt-3';
      // This HTML comes from the server template, which escapes uploaded text
      report.innerHTML = event.report_html;
      alert.appendChild(report);
    }
    results.replaceChildren(alert);
    status.textContent = '';
    status.hidden = true;
  }

  async function readProgress(response, currentRequest) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8', {fatal: true});
    let pending = '';
    let nextIndex = 0;
    let activeIndex = -1;
    let lastProgress = null;
    let complete = null;

    function handleEvent(event) {
      if (!event || complete) throw new Error('Unexpected upload event');
      if (event.type === 'file_start') {
        if (activeIndex !== -1 || event.index !== nextIndex || nextIndex >= fileRows.length) {
          throw new Error('Unexpected file order');
        }
        activeIndex = event.index;
        lastProgress = null;
        setFileState(activeIndex, 'processing', 'Processing');
        showStatus(`Processing file ${activeIndex + 1} of ${fileRows.length}…`);
      } else if (event.type === 'file_progress') {
        const phases = {parsing: 0, validating: 1, saving: 2};
        if (activeIndex < 0 || event.index !== activeIndex ||
            !Object.prototype.hasOwnProperty.call(phases, event.stage)) {
          throw new Error('Unexpected object progress');
        }
        if (event.stage === 'parsing') {
          if (lastProgress || event.completed !== 0 || event.total !== null) {
            throw new Error('Unexpected reading progress');
          }
        } else if (!Number.isInteger(event.completed) || !Number.isInteger(event.total) ||
            event.total < 1 || event.completed < 0 || event.completed > event.total) {
          throw new Error('Invalid object count');
        }
        if (lastProgress && (phases[event.stage] < phases[lastProgress.stage] ||
            (lastProgress.total !== null && event.total !== lastProgress.total) ||
            (event.stage === lastProgress.stage && event.completed < lastProgress.completed))) {
          throw new Error('Regressing object progress');
        }
        if (event.stage === 'saving' && lastProgress?.stage !== 'saving' &&
            (lastProgress?.stage !== 'validating' || lastProgress.completed !== event.total)) {
          throw new Error('Saving before all objects were checked');
        }
        lastProgress = event;
        if (event.stage === 'parsing') {
          setFileState(activeIndex, 'parsing', 'Reading');
          showStatus(`Reading file ${activeIndex + 1} of ${fileRows.length}…`);
        } else {
          const action = event.stage === 'validating' ? 'Checking' : 'Saving';
          setFileState(activeIndex, event.stage, `${action} ${event.completed} / ${event.total}`);
          showStatus(event.stage === 'saving'
            ? 'Saving in progress. Uploaded is confirmed only after the whole file succeeds.'
            : '');
        }
      } else if (event.type === 'file_result') {
        if (activeIndex < 0 || event.index !== activeIndex ||
            !['uploaded', 'failed'].includes(event.status) ||
            !Number.isInteger(event.saved_count) || event.saved_count < 0 ||
            (event.status === 'failed' && event.saved_count !== 0)) {
          throw new Error('Unexpected file result');
        }
        if (event.status === 'uploaded' && lastProgress &&
            (lastProgress.stage !== 'saving' || lastProgress.completed !== event.saved_count ||
             event.saved_count !== lastProgress.total)) {
          throw new Error('Incomplete object results');
        }
        let label = event.status === 'uploaded' ? 'Uploaded' : 'Failed';
        if (lastProgress && Number.isInteger(lastProgress.total)) {
          const checked = lastProgress.stage === 'saving' ? lastProgress.total : lastProgress.completed;
          label = `Checked ${checked} / ${lastProgress.total} · ${event.status === 'uploaded' ? 'Uploaded' : 'Not uploaded'}`;
        }
        setFileState(activeIndex, event.status, label);
        activeIndex = -1;
        nextIndex += 1;
      } else if (event.type === 'complete') {
        if (activeIndex !== -1 || nextIndex !== fileRows.length ||
            typeof event.summary !== 'string' || typeof event.report_html !== 'string' ||
            !['success', 'warning', 'error'].includes(event.level)) {
          throw new Error('Incomplete upload results');
        }
        complete = event;
      } else {
        throw new Error('Unknown upload event');
      }
    }

    try {
      while (true) {
        const chunk = await reader.read();
        if (currentRequest !== requestId) return;
        pending += decoder.decode(chunk.value, {stream: !chunk.done});
        let end = pending.indexOf('\n');
        while (end !== -1) {
          const line = pending.slice(0, end).trim();
          pending = pending.slice(end + 1);
          if (line) handleEvent(JSON.parse(line));
          end = pending.indexOf('\n');
        }
        if (chunk.done) break;
      }
      if (pending.trim() || !complete) throw new Error('Truncated upload response');
      displayReport(complete);
    } finally {
      reader.cancel().catch(function() {});
      reader.releaseLock();
    }
  }

  async function uploadFiles(currentRequest) {
    requestController = new AbortController();
    try {
      const response = await fetch(form.action || window.location.href, {
        method: 'POST',
        body: new FormData(form),
        headers: {Accept: 'application/x-ndjson', 'X-Upload-Progress': 'objects'},
        credentials: 'same-origin',
        signal: requestController.signal,
      });
      if (currentRequest !== requestId) return;
      if (response.redirected) {
        showRejected('Your session has expired. Sign in again, then select the files to upload.');
        return;
      }
      if (response.status === 403) {
        showRejected('The upload was not accepted. Reload this page and sign in again if needed.');
        return;
      }
      if (response.status === 413) {
        showRejected(sizeRejection);
        return;
      }
      if (response.status === 429) {
        showRejected('Too many upload attempts. Please wait before selecting files to try again.');
        return;
      }
      if (response.status === 503) {
        showUnconfirmed();
        showStatus('Uploading is temporarily unavailable. Check My Data before selecting files to upload again.');
        return;
      }
      const contentType = response.headers.get('Content-Type') || '';
      if ([400, 409].includes(response.status) && contentType.includes('application/json')) {
        const error = await response.json();
        if (currentRequest !== requestId) return;
        showRejected(typeof error.error === 'string' ? error.error : 'The upload was not accepted. Check your files and try again.');
        return;
      }
      if (!response.ok || !contentType.includes('application/x-ndjson') || !response.body) {
        throw new Error('Unexpected upload response');
      }
      await readProgress(response, currentRequest);
    } catch (error) {
      if (currentRequest === requestId) showUnconfirmed();
    } finally {
      if (currentRequest === requestId) {
        requestController = null;
        setUploading(false);
      }
    }
  }

  function startElapsed(createdAt) {
    if (elapsedTimer) return;
    startedAt = Date.parse(createdAt) || Date.now();
    elapsedTimer = window.setInterval(function() {
      if (status.hidden) return;
      const seconds = Math.floor((Date.now() - startedAt) / 1000);
      status.textContent = `${lastMessage} · ${seconds}s elapsed`;
      if (seconds >= 30 && host.getState().transferring) {
        status.textContent += '. You can browse the sidebar while this upload continues.';
      }
    }, 1000);
  }

  function stopElapsed() {
    window.clearInterval(elapsedTimer);
    elapsedTimer = null;
  }

  function renderJob(job) {
    if (ignoreJobUpdates) return;
    if (activeSubmissionId && job.submission_id !== activeSubmissionId) return;
    if (!uploading && !selectionSubmitted && input.files.length) return;
    if (displayedJobId !== job.id || fileRows.length !== job.files.length) {
      if (fileRows.length !== job.files.length || !uploading) updateSelectedFiles(job.files);
      displayedJobId = job.id;
    }
    selectionSubmitted = true;
    const labels = {
      waiting: 'Waiting', parsing: 'Reading', validating: 'Checking', saving: 'Saving',
      uploaded: 'Uploaded', failed: 'Failed', unconfirmed: 'Unconfirmed',
    };
    job.files.forEach(function(file, index) {
      let label = labels[file.status] || 'Unconfirmed';
      if (file.status === 'validating' && Number.isInteger(file.object_count)) {
        label = `Checking ${file.validated_count} / ${file.object_count}`;
      } else if (file.status === 'saving' && Number.isInteger(file.object_count)) {
        label = `Saving ${file.saving_count || 0} / ${file.object_count}`;
      } else if (file.status === 'uploaded') {
        label = `Uploaded · ${file.saved_count} objects`;
      } else if (file.status === 'failed' && file.failed_object_count) {
        label = `Not uploaded · ${file.failed_object_count} objects need changes`;
      }
      if (['uploaded', 'failed'].includes(file.status) &&
          Number.isInteger(file.validated_count) && Number.isInteger(file.object_count)) {
        label = `Checked ${file.validated_count} / ${file.object_count} · ${label}`;
      }
      setFileState(index, file.status, label);
    });
    const finished = ['completed', 'interrupted', 'rejected'].includes(job.status);
    setUploading(!finished);
    if (finished) {
      stopElapsed();
      displayReport({usage: job.usage, level: job.level === 'info' ? 'warning' : job.level,
        summary: job.summary || 'Upload finished.', report_html: job.report_html || ''});
    } else {
      const saving = job.files.some(file => file.status === 'saving');
      if (saving) showStatus('Saving in progress. Uploaded is confirmed only after the whole file succeeds.');
      startElapsed(job.created_at);
    }
  }

  async function recoverSubmission(submissionId, message) {
    try {
      const response = await fetch(form.dataset.jobsUrl, {
        credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'},
      });
      if (response.ok && !response.redirected) {
        const result = await response.json();
        if (result.job?.submission_id === submissionId) {
          host.accept(result.job);
          return;
        }
      }
    } catch (_) {}
    if (transferProgress) transferProgress.hidden = true;
    showUnconfirmed();
    showStatus(message);
    stopElapsed();
    setUploading(false);
    host.fail(message);
  }

  function uploadJob() {
    const request = new XMLHttpRequest();
    const data = new FormData(form);
    const randomBytes = crypto.getRandomValues(new Uint8Array(16));
    randomBytes[6] = (randomBytes[6] & 15) | 64;
    randomBytes[8] = (randomBytes[8] & 63) | 128;
    const hex = Array.from(randomBytes, byte => byte.toString(16).padStart(2, '0')).join('');
    activeSubmissionId = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    data.append('submission_id', activeSubmissionId);
    const submissionId = activeSubmissionId;
    displayedJobId = null;
    if (!transferProgress) {
      transferProgress = document.createElement('progress');
      transferProgress.setAttribute('aria-label', 'File transfer progress');
      transferProgress.max = 100;
      transferProgress.style.cssText = 'display:block;width:240px;max-width:100%;margin:8px auto';
      status.before(transferProgress);
    }
    transferProgress.hidden = false;
    transferProgress.value = 0;
    fileRows.forEach(function(file, index) {
      setFileState(index, 'sending', 'Sending');
    });
    startElapsed();
    request.open('POST', form.dataset.jobsUrl);
    request.timeout = 60 * 60 * 1000;
    request.setRequestHeader('Accept', 'application/json');
    request.upload.addEventListener('progress', function(event) {
      host.progress(event.loaded, event.lengthComputable ? event.total : 0);
      if (event.lengthComputable) transferProgress.value = event.loaded / event.total * 100;
      else transferProgress.removeAttribute('value');
    });
    request.upload.addEventListener('load', function() {
      transferProgress.value = 100;
      host.received();
    });
    request.addEventListener('load', function() {
      let result;
      try { result = JSON.parse(request.responseText); } catch (_) {}
      if (request.status === 202 && result?.job?.submission_id === submissionId) {
        transferProgress.hidden = true;
        host.accept(result.job);
        return;
      }
      if ([400, 403, 409, 413, 429].includes(request.status)) {
        let message = 'The upload was not accepted. Reload this page and sign in again if needed.';
        if (request.status === 413) message = sizeRejection;
        else if (result?.error) message = result.error;
        else if (request.status === 429) message = 'Too many upload attempts. Please wait before selecting files to try again.';
        showRejected(message);
        stopElapsed();
        setUploading(false);
        transferProgress.hidden = true;
        host.fail(message);
        return;
      }
      recoverSubmission(submissionId, 'The upload result could not be confirmed. Check My Data before selecting files to upload again.');
    });
    request.addEventListener('error', function() {
      recoverSubmission(submissionId, 'The connection was interrupted. Check My Data before selecting files to upload again.');
    });
    request.addEventListener('abort', function() {
      recoverSubmission(submissionId, 'The upload result could not be confirmed. Check My Data before selecting files to upload again.');
    });
    request.addEventListener('timeout', function() {
      recoverSubmission(submissionId, 'The upload is taking too long to confirm. Check My Data before selecting files to upload again.');
    });
    request.send(data);
  }

  if (usesJobs) {
    host.subscribe(function(state) {
      if (state.authExpired) {
        stopElapsed();
        resetFileSelection();
        results.replaceChildren();
        setUploading(false);
        submitButton.disabled = true;
      }
      if (ignoreJobUpdates && state.job && !state.authExpired) return;
      if (state.message) showStatus(state.messageStage === 'validating' ? '' : state.message);
      if (state.job) renderJob(state.job);
    });
  }

  form.addEventListener('submit', function(e) {
    if (paused || uploading || selectionSubmitted) {
      e.preventDefault();
      return;
    }
    if (!input.files.length) {
      e.preventDefault();
      status.textContent = 'Choose at least one JSON file to upload.';
      status.hidden = false;
      return;
    }
    if (input.files.length > maxFiles) {
      e.preventDefault();
      updateSelectedFiles(Array.from(input.files));
      return;
    }
    if (!checkSelectionSize(Array.from(input.files))) {
      e.preventDefault();
      submitButton.disabled = true;
      return;
    }
    ignoreJobUpdates = false;
    if (usesJobs && !host.start()) {
      e.preventDefault();
      showStatus('An upload is already in progress. Wait for its result before selecting more files.');
      return;
    }
    selectionSubmitted = true;
    notice.textContent = '';
    results.replaceChildren();
    setUploading(true);
    if (usesJobs) {
      e.preventDefault();
      uploadJob();
      return;
    }
    const supportsStreaming = typeof fetch === 'function' && typeof ReadableStream === 'function' &&
      typeof TextDecoder === 'function' && typeof AbortController === 'function' &&
      typeof Response === 'function' && 'body' in Response.prototype;
    if (!supportsStreaming) {
      showStatus('Uploading and checking files…');
      return;
    }
    e.preventDefault();
    showStatus('Sending files…');
    uploadFiles(++requestId);
  });

  box.addEventListener('click', function(e) {
    if (paused || uploading) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);

  window.addEventListener('pageshow', function(e) {
    if (usesJobs && e.persisted) {
      const state = host.getState();
      if (state.job) {
        renderJob(state.job);
        host.resume();
      } else if (state.transferring && activeSubmissionId) {
        recoverSubmission(activeSubmissionId, 'The upload result could not be confirmed. Check My Data before selecting files to upload again.');
      }
      return;
    }
    if (e.persisted && uploading) {
      requestId += 1;
      if (requestController) requestController.abort();
      requestController = null;
      showUnconfirmed();
      setUploading(false);
    } else if (!selectionSubmitted) {
      setUploading(false);
      updateSelectedFiles(Array.from(input.files));
    }
  });

  function handlePageDrag(e) {
    e.preventDefault();
    e.stopPropagation();
    showDragHighlight();
  }

  function handlePageDragLeave(e) {
    e.preventDefault();
    e.stopPropagation();
    hideDragHighlightSoon();
  }

  function handlePageDragEnd(e) {
    e.preventDefault();
    e.stopPropagation();
    box.classList.remove('drag-active');
  }

  window.addEventListener('dragenter', handlePageDrag, true);
  window.addEventListener('dragover', handlePageDrag, true);
  window.addEventListener('dragleave', handlePageDragLeave, true);
  window.addEventListener('dragend', handlePageDragEnd, true);

  window.addEventListener('drop', function(e) {
    e.preventDefault();
    box.classList.remove('drag-active');
    if (e.dataTransfer?.files.length) appendFiles(e.dataTransfer.files);
  }, true);

  removeBtn.addEventListener('click', function(e) {
    e.preventDefault();
    e.stopPropagation();
    if (uploading) return;
    ignoreJobUpdates = true;
    resetFileSelection();
    input.focus();
  });
});
