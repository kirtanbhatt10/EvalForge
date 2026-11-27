import { Link } from "react-router-dom";

export default function NotFound() {
  return (
    <div className="py-20 text-center">
      <h1 className="text-lg font-semibold">This page doesn't exist</h1>
      <p className="mt-1 text-sm text-muted">Check the address, or go back to the overview.</p>
      <Link to="/" className="mt-4 inline-block text-sm text-heat hover:underline">Open overview</Link>
    </div>
  );
}
