(() => {
  // The upload host owns any embedded navigation.
  if (window !== window.top) return;
  const {account, status, home} = document.currentScript.dataset;
  let channel;
  try {
    channel = new window.BroadcastChannel('account-state');
    channel.postMessage({account});
  } catch {
    // Restricted storage contexts still have focus and visibility checks.
  }
  if (!account) {
    channel?.close();
    return;
  }

  let pending = false;
  let leaving = false;
  async function check() {
    if (pending || leaving) return;
    pending = true;
    try {
      const result = await window.fetch(status, {
        credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: {'X-Requested-With': 'XMLHttpRequest'},
      });
      if (!result.ok) return;
      const state = await result.json();
      if (state.account === null || (typeof state.account === 'string' && state.account !== account)) {
        leaving = true;
        document.documentElement.hidden = true;
        document.body.replaceChildren();
        window.location.replace(home);
      }
    } catch {
      // A transient network failure should not discard an active form.
    } finally {
      pending = false;
    }
  }

  if (channel) {
    channel.onmessage = event => {
      if (event.data?.account !== account) check();
    };
  }
  function checkVisible() {
    if (document.visibilityState === 'visible') check();
  }
  window.addEventListener('focus', checkVisible);
  document.addEventListener('visibilitychange', checkVisible);
  window.setInterval(checkVisible, 120000);

  // History restoration can resurrect a page after its share has been revoked.
  window.addEventListener('pagehide', event => {
    channel?.close();
    if (event.persisted) document.documentElement.hidden = true;
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) window.location.replace(window.location.href.split('#')[0]);
  });
})();
