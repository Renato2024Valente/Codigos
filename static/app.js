\
async function postJSON(url, csrfToken) {
  const res = await fetch(url, {
    credentials: 'same-origin',
    method: "POST",
    headers: { "X-CSRFToken": csrfToken }
  });
  return await res.json();
}

function copyText(text) {
  return navigator.clipboard.writeText(text);
}

function toast(msg) {
  const el = document.getElementById("liveToast");
  if (!el) { alert(msg); return; }
  el.querySelector(".toast-body").textContent = msg;
  const t = new bootstrap.Toast(el);
  t.show();
}

async function shareSnippet(snippetId, csrfToken) {
  const data = await postJSON(`/snippets/${snippetId}/share`, csrfToken);
  if (data.ok) {
    const input = document.getElementById("shareLinkInput");
    input.value = data.share_url;
    document.getElementById("shareBox").classList.remove("d-none");
    toast(data.already ? "Link já existia — pronto!" : "Link criado!");
  } else {
    toast("Não consegui gerar o link. Se aparecer CSRF, atualize a página.");
    console.error(data.error);
  }
}

async function revokeShare(snippetId, csrfToken) {
  const data = await postJSON(`/snippets/${snippetId}/revoke`, csrfToken);
  if (data.ok) {
    document.getElementById("shareBox").classList.add("d-none");
    toast("Link revogado.");
  } else {
    toast("Não consegui revogar o link.");
    console.error(data.error);
  }
}

window.COFRE = { shareSnippet, revokeShare, copyText, toast };
