import { Card, CardContent, Link, List, ListItem, ListItemText, Typography } from "@mui/material";
import { PROJECT_URL } from "../../utils/format";

export function PrivacyPage() {
  return (
    <Card sx={{ maxWidth: 820, mx: "auto" }}>
      <CardContent sx={{ p: { xs: 3, md: 4 } }}>
        <Typography variant="h3" gutterBottom>
          Privacidade e termos
        </Typography>
        <Typography variant="body1" paragraph>
          <strong>Navegar e buscar não exige conta nem cookies.</strong> Criar conta é opcional e serve apenas para guardar seu histórico de vagas.
        </Typography>

        <Typography variant="h5" sx={{ mt: 3, mb: 1 }}>
          Dados que guardamos (somente com conta)
        </Typography>
        <List dense>
          <ListItem disableGutters><ListItemText primary="E-mail: usado apenas para identificar a conta (não enviamos e-mails)." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Senha e código de recuperação: armazenados apenas como hash seguro (scrypt / SHA-256)." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Histórico: vagas abertas aqui, cliques para o site oficial e marcação manual de candidatura." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Apelido público e comentários: seu e-mail nunca é exibido; excluir a conta remove seus comentários." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Cookie de sessão estritamente necessário (30 dias). Sem cookies de anúncio ou rastreamento." /></ListItem>
        </List>

        <Typography variant="h5" sx={{ mt: 3, mb: 1 }}>
          Projeto e suporte
        </Typography>
        <Typography variant="body2" color="text.secondary" paragraph>
          Para sugestões, problemas técnicos ou dúvidas gerais, consulte o{" "}
          <Link href={PROJECT_URL} target="_blank" rel="noopener noreferrer">
            repositório do JobFinder no GitHub
          </Link>
          . Não publique dados pessoais, senhas ou códigos de recuperação em discussões públicas.
        </Typography>

        <Typography variant="h5" sx={{ mt: 3, mb: 1 }}>
          Seus direitos (LGPD)
        </Typography>
        <List dense>
          <ListItem disableGutters><ListItemText primary="Acesso e portabilidade: em Minha conta você exporta todos os seus dados em JSON." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Exclusão: em Minha conta você apaga permanentemente sua conta, histórico e comentários." /></ListItem>
          <ListItem disableGutters><ListItemText primary="Não vendemos nem compartilhamos seus dados com terceiros." /></ListItem>
        </List>
      </CardContent>
    </Card>
  );
}
