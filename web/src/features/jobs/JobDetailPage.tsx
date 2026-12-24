import { useEffect, useState } from "react";
import { Link as RouterLink, useParams } from "react-router-dom";
import { Alert, Button, Stack } from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import { apiRequest } from "../../api/client";
import type { FacetsResponse } from "../../api/types";
import { JobDetailPanel } from "./JobDetailPanel";

export function JobDetailPage() {
  const { id } = useParams();
  const [facets, setFacets] = useState<FacetsResponse | null>(null);
  const jobId = Number(id);

  useEffect(() => {
    apiRequest<FacetsResponse>("/api/v1/facets")
      .then(setFacets)
      .catch(() => setFacets(null));
  }, []);

  if (!Number.isInteger(jobId) || jobId <= 0) {
    return <Alert severity="warning">Identificador de vaga inválido.</Alert>;
  }

  return (
    <Stack spacing={2.5} sx={{ maxWidth: 920, mx: "auto" }}>
      <Button component={RouterLink} to="/" startIcon={<ArrowBackIcon />} sx={{ alignSelf: "flex-start" }}>
        Voltar para as vagas
      </Button>
      <JobDetailPanel jobId={jobId} facets={facets} standalone />
    </Stack>
  );
}
