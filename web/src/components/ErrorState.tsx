export function ErrorState({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="grid min-h-screen place-items-center px-6">
      <div className="glass max-w-sm p-8 text-center" role="alert">
        <h1 className="text-2xl font-extralight tracking-tight">Something went wrong</h1>
        <p className="mt-3 text-muted">The dashboard could not load. Try again in a moment.</p>
        <button
          type="button"
          onClick={onRetry}
          className="mt-6 rounded-full bg-ink px-8 py-3 font-medium text-[#121826]"
        >
          Retry
        </button>
      </div>
    </div>
  );
}
