import { Button, FormControl, InputLabel, MenuItem, Select, Stack, Typography } from "@mui/material";
import FilterListIcon from "@mui/icons-material/FilterList";
import type { FacetsResponse } from "../../api/types";

export interface JobFilterValues {
  q: string;
  familia: string;
  nivel: string;
  modo: string;
  pais: string;
  uf: string;
  cidade: string;
  empresa: string;
  periodo: string;
  ordem: string;
}

interface Props {
  values: JobFilterValues;
  facets: FacetsResponse | null;
  onChange: (patch: Partial<JobFilterValues>) => void;
  onReset: () => void;
}

function FacetSelect({
  label,
  value,
  allLabel,
  labels,
  counts,
  onChange,
}: {
  label: string;
  value: string;
  allLabel: string;
  labels: Record<string, string>;
  counts: Record<string, number>;
  onChange: (next: string) => void;
}) {
  const entries = Object.entries(labels).filter(([k]) => (counts[k] || 0) > 0 || value === k);
  return (
    <FormControl size="small" fullWidth>
      <InputLabel>{label}</InputLabel>
      <Select label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        <MenuItem value="">{allLabel}</MenuItem>
        {entries.map(([k, lbl]) => (
          <MenuItem key={k} value={k}>
            {lbl} ({counts[k] || 0})
          </MenuItem>
        ))}
      </Select>
    </FormControl>
  );
}

export function FilterControls({ values, facets, onChange, onReset }: Props) {
  const ufLabels: Record<string, string> = {};
  if (facets) {
    for (const [uf, name] of Object.entries(facets.labels.uf)) {
      ufLabels[uf] = `${uf} — ${name}`;
    }
  }
  const hasFilters = Boolean(
    values.familia || values.nivel || values.modo || values.pais || values.uf || values.cidade || values.empresa || values.periodo,
  );

  return (
    <Stack spacing={2}>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Stack direction="row" spacing={1} alignItems="center">
          <FilterListIcon fontSize="small" color="primary" />
          <Typography variant="subtitle1" fontWeight={700}>
            Filtros
          </Typography>
        </Stack>
        {hasFilters && (
          <Button size="small" onClick={onReset} sx={{ px: 1 }}>
            Limpar
          </Button>
        )}
      </Stack>

      <FacetSelect
        label="Área de atuação"
        value={values.familia}
        allLabel="Todas as áreas"
        labels={facets?.labels.familia || {}}
        counts={facets?.familia || {}}
        onChange={(familia) => onChange({ familia })}
      />
      <FacetSelect
        label="Senioridade"
        value={values.nivel}
        allLabel="Todos os níveis"
        labels={facets?.labels.nivel || {}}
        counts={facets?.nivel || {}}
        onChange={(nivel) => onChange({ nivel })}
      />
      <FacetSelect
        label="Modalidade"
        value={values.modo}
        allLabel="Todas as modalidades"
        labels={facets?.labels.modo || {}}
        counts={facets?.modo || {}}
        onChange={(modo) => onChange({ modo })}
      />

      <FormControl size="small" fullWidth>
        <InputLabel>Local</InputLabel>
        <Select label="Local" value={values.pais} onChange={(e) => onChange({ pais: e.target.value })}>
          <MenuItem value="">Qualquer lugar</MenuItem>
          <MenuItem value="br">Brasil ({facets?.pais.br ?? 0})</MenuItem>
          <MenuItem value="br_global">Brasil + remoto sem país</MenuItem>
          <MenuItem value="exterior">Exterior ({facets?.pais.exterior ?? 0})</MenuItem>
          <MenuItem value="global">Remoto sem país ({facets?.pais.global ?? 0})</MenuItem>
        </Select>
      </FormControl>

      <FacetSelect
        label="Estado"
        value={values.uf}
        allLabel="Todos os estados"
        labels={ufLabels}
        counts={facets?.uf || {}}
        onChange={(uf) => onChange({ uf, cidade: "" })}
      />

      <FormControl size="small" fullWidth disabled={!values.uf || !(facets?.cidades.length)}>
        <InputLabel>Cidade</InputLabel>
        <Select label="Cidade" value={values.cidade} onChange={(e) => onChange({ cidade: e.target.value })}>
          <MenuItem value="">{values.uf ? "Todas as cidades" : "Escolha um estado"}</MenuItem>
          {(facets?.cidades || []).map((c) => (
            <MenuItem key={c.key} value={c.key}>
              {c.name} ({c.count})
            </MenuItem>
          ))}
        </Select>
      </FormControl>

      <FormControl size="small" fullWidth>
        <InputLabel>Publicada</InputLabel>
        <Select label="Publicada" value={values.periodo} onChange={(e) => onChange({ periodo: e.target.value })}>
          <MenuItem value="">Qualquer data</MenuItem>
          <MenuItem value="1">Últimas 24 h</MenuItem>
          <MenuItem value="7">Últimos 7 dias</MenuItem>
          <MenuItem value="30">Últimos 30 dias</MenuItem>
        </Select>
      </FormControl>
    </Stack>
  );
}
