// Keeps track of the login token in the browser.
// The token is sent as "Authorization: Bearer <token>" on every API call that changes data.
// The server also keeps a login cookie, which it uses to show the website pages.

let currentUser = null;
let fetchPromise = null;

// Get the logged-in user from /api/user/me, or null if not logged in
export async function getCurrentUser() {
  if (currentUser) {
    return currentUser;
  }
  // Return the fetch that is already running, so the API is not called twice
  if (fetchPromise) {
    return fetchPromise;
  }
  const token = getToken();
  if (!token) {
    return null;
  }
  fetchPromise = (async () => {
    try {
      const response = await fetch("/api/user/me", {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (response.ok) {
        currentUser = await response.json();
        return currentUser;
      }
      // The token is fake or has expired
      localStorage.removeItem("access_token");
      return null;
    } catch (error) {
      console.error("Error fetching the current user: ", error);
      return null;
    } finally {
      fetchPromise = null;
    }
  })();
  return fetchPromise;
}

// Log out: delete the token here and ask the server to delete the login cookie
export async function logout() {
  localStorage.removeItem("access_token");
  currentUser = null;
  try {
    await fetch("/api/user/logout", { method: "POST" });
  } finally {
    window.location.href = "/login";
  }
}

export function getToken() {
  return localStorage.getItem("access_token");
}

export function setToken(token) {
  localStorage.setItem("access_token", token);
}

// Forget the saved user, so the next getCurrentUser() asks the API again
export function clearUserCache() {
  currentUser = null;
}
