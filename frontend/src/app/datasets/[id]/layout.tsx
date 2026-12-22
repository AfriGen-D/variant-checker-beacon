import type { Metadata } from 'next';

// The route param arrives percent-encoded; a stray "%" must not throw.
function readable(id: string): string {
  try {
    return decodeURIComponent(id);
  } catch {
    return id;
  }
}

// The page is a client component, so the title is set here from the route.
export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  return { title: `Dataset ${readable(id)}` };
}

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
