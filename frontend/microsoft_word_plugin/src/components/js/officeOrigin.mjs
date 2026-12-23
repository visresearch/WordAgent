// Use the manifest's HTTPS origin for every Word pane, including image export.
// Older builds cached the HTTP-only WPS endpoint in localStorage.
const location = globalThis.location;
export const officeOrigin = location?.protocol === 'https:' && location.hostname === 'localhost'
  ? location.origin
  : 'https://localhost:3000';
