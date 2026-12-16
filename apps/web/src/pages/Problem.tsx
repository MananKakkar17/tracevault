import { Link } from "react-router";

export function NotFound() {
  return (
    <div className="mx-auto w-full max-w-md px-5 py-24 text-center">
      <title>Page not found</title>
      <h1 className="text-3xl font-bold">There is no page here</h1>
      <p className="mt-2 text-muted">Check the address, or start again from the beginning.</p>
      <Link to="/" className="btn-primary mt-6">
        Go to the start
      </Link>
    </div>
  );
}

/** Shown if something in the app throws. */
export function Crashed() {
  return (
    <div className="mx-auto max-w-md px-5 py-24 text-center">
      <h1 className="text-3xl font-bold">This screen stopped working</h1>
      <p className="mt-2 text-muted">Reload the page to continue. Nothing you typed was sent twice.</p>
      <button type="button" onClick={() => window.location.reload()} className="btn-primary mt-6">
        Reload
      </button>
    </div>
  );
}
