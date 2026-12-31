import { Container } from '@/components/layout/Container';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/Card';

// The public Beacon runs the boolean URL config, which serves no Swagger UI or
// ReDoc. List only routes that config answers (beacon_api/urls_boolean.py).
const ENDPOINTS = [
  { path: '/api/info', about: 'Beacon identity, version and organisation' },
  { path: '/api/service-info', about: 'GA4GH service-info description of this service' },
  { path: '/api/configuration', about: 'Entry types and default granularity' },
  { path: '/api/entry_types', about: 'Kinds of record this Beacon describes' },
  { path: '/api/map', about: 'Endpoints this Beacon exposes' },
  { path: '/api/datasets', about: 'Datasets available to query' },
  { path: '/api/filtering_terms', about: 'Terms that can narrow a query' },
];

const EXAMPLE_QUERY =
  '/api/g_variants?assemblyId=GRCh38&referenceName=22&start=16050074&referenceBases=A&alternateBases=G';

export default function DocsPage() {
  return (
    <Container size="md" className="py-8">
      <h1 className="text-4xl font-bold mb-2">API Documentation</h1>
      <p className="text-muted-foreground mb-8">
        This Beacon answers read-only GA4GH Beacon v2 requests. Each link below returns JSON.
      </p>
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle role="heading" aria-level={2}>Endpoints</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {ENDPOINTS.map(({ path, about }) => (
                <li key={path}>
                  <a href={path} className="font-mono text-sm text-primary underline break-all">
                    {path}
                  </a>
                  <span className="block text-sm text-muted-foreground">{about}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle role="heading" aria-level={2}>Variant query</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <p>
              <code>start</code> is 0-based: it is one less than the position written in a VCF.
            </p>
            <a href={EXAMPLE_QUERY} className="font-mono text-primary underline break-all">
              {EXAMPLE_QUERY}
            </a>
            <p>
              The full specification is at{' '}
              <a
                href="https://docs.genomebeacons.org/"
                target="_blank"
                rel="noopener noreferrer"
                className="text-primary underline"
              >
                docs.genomebeacons.org
              </a>
              .
            </p>
          </CardContent>
        </Card>
      </div>
    </Container>
  );
}
