// Login no Keycloak com authorization code e PKCE.
const Auth = (() => {
  const base = `${location.origin}/realms/natal/protocol/openid-connect`;
  const client = "natal-web";
  const home = `${location.origin}/app/`;
  const store = sessionStorage;

  const encode = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));
  const tokens = () => JSON.parse(store.getItem("tokens") || "null");

  async function login() {
    const verifier = random();
    const state = random();
    store.setItem("pkce", JSON.stringify({ verifier, state }));
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
    location.assign(`${base}/auth?` + new URLSearchParams({
      client_id: client, redirect_uri: home, response_type: "code", scope: "openid profile email", state,
      code_challenge: encode(new Uint8Array(digest)), code_challenge_method: "S256",
    }));
    return new Promise(() => {});
  }

  async function request(params) {
    const response = await fetch(`${base}/token`, {
      method: "POST", body: new URLSearchParams({ client_id: client, ...params }),
    });
    if (!response.ok) return false;
    const data = await response.json();
    store.setItem("tokens", JSON.stringify({
      access: data.access_token, refresh: data.refresh_token, id: data.id_token,
      expires: Date.now() + (data.expires_in - 15) * 1000,
    }));
    return true;
  }

  async function start() {
    const query = new URLSearchParams(location.search);
    const pending = JSON.parse(store.getItem("pkce") || "null");
    if (query.has("code") || query.has("error")) history.replaceState(null, "", home);
    if (query.has("code") && pending && query.get("state") === pending.state) {
      store.removeItem("pkce");
      if (await request({ grant_type: "authorization_code", code: query.get("code"),
                          redirect_uri: home, code_verifier: pending.verifier })) return;
    }
    if (!tokens()) await login();
  }

  async function token() {
    let current = tokens();
    if (current && Date.now() < current.expires) return current.access;
    if (current && await request({ grant_type: "refresh_token", refresh_token: current.refresh })) {
      return tokens().access;
    }
    store.removeItem("tokens");
    return login();
  }

  function claims(jwt) {
    if (!jwt) return {};
    try {
      const part = jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      const bytes = Uint8Array.from(atob(part), character => character.charCodeAt(0));
      return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
      return {};
    }
  }

  async function profile() {
    const access = await token();
    const current = tokens();
    const fallback = { ...claims(current?.access), ...claims(current?.id) };
    try {
      const response = await fetch(`${base}/userinfo`, { headers: { Authorization: `Bearer ${access}` } });
      if (response.ok) return { ...fallback, ...await response.json() };
    } catch { /* Os dados do token ainda podem ser exibidos. */ }
    return fallback;
  }

  function logout() {
    const current = tokens();
    store.clear();
    location.assign(`${base}/logout?` + new URLSearchParams({
      client_id: client, post_logout_redirect_uri: home, ...(current?.id && { id_token_hint: current.id }),
    }));
  }

  return { start, token, profile, logout, forget: () => store.removeItem("tokens"), login };
})();
