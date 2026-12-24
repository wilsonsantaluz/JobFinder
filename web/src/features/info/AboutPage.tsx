import { Box, Button, Card, CardContent, List, ListItem, ListItemText, Stack, Typography } from "@mui/material";

export function AboutPage() {
  return (
    <Card sx={{ maxWidth: 820, mx: "auto" }}>
      <CardContent sx={{ p: { xs: 3, md: 4 } }}>
        <Typography variant="h3" gutterBottom>
          Como funciona
        </Typography>
        <Typography variant="body1" color="text.secondary" paragraph>
          O JobFinder lê periodicamente as <strong>páginas de carreira e as APIs públicas</strong> das empresas
          (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Gupy, InHire e Sólides) e guarda apenas vagas de{" "}
          <strong>tecnologia</strong>: desenvolvimento, dados, IA, DevOps/SRE, segurança, QA, arquitetura e liderança técnica.
          É gratuito e independente: não vende análise de currículo nem intermedia candidaturas.
        </Typography>

        <Typography variant="h5" sx={{ mt: 3, mb: 1 }}>
          Frescor das vagas
        </Typography>
        <List dense>
          <ListItem disableGutters>
            <ListItemText primary="Cada fonte é relida a cada 6 horas, e cada vaga exibe quando foi verificada pela última vez." />
          </ListItem>
          <ListItem disableGutters>
            <ListItemText primary="Uma vaga some da busca quando deixa de aparecer na listagem oficial. Falhas de rede nunca encerram vagas." />
          </ListItem>
          <ListItem disableGutters>
            <ListItemText primary="Vagas não confirmadas há mais de 3 dias deixam de ser exibidas." />
          </ListItem>
          <ListItem disableGutters>
            <ListItemText primary="O selo Nova indica vagas que surgiram após a primeira leitura inicial da empresa." />
          </ListItem>
        </List>

        <Typography variant="h5" sx={{ mt: 3, mb: 1 }}>
          Integrações e API
        </Typography>
        <Box sx={{ mt: 2 }}>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
            <Button component="a" href="/docs" variant="contained">
              Documentação OpenAPI (/docs)
            </Button>
            <Button component="a" href="/api/v1/jobs" variant="outlined">
              API JSON (/api/v1/jobs)
            </Button>
            <Button component="a" href="/feed.xml" variant="outlined">
              Feed Atom (/feed.xml)
            </Button>
          </Stack>
        </Box>
      </CardContent>
    </Card>
  );
}
