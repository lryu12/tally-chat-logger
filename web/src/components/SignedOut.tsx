export function SignedOut() {
  return (
    <div className="grid min-h-screen place-items-center px-6">
      <div className="glass max-w-sm p-8 text-center">
        <h1 className="text-3xl font-extralight tracking-tight">Tally</h1>
        <p className="mt-3 leading-relaxed text-muted">
          Send <code className="text-ink">/dashboard</code> to the bot and open the link it
          replies with.
        </p>
      </div>
    </div>
  );
}
