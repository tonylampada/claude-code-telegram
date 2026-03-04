# Plano: Refactoring de Upload para Text-Image-Pairs

## Contexto

O refactoring de uploads via backend já foi feito para:
- object-detection, instance-segmentation, semantic-segmentation, keypoint-detection (1ª fase)
- classification (PR #10048, mergeado 24/02/2026)

Falta: **text-image-pairs**

---

## Análise do padrão seguido no PR #10048 (classification)

O PR de classification mexeu em exatamente **5 arquivos**:

| Arquivo | O que mudou |
|---|---|
| `uploadFunctionality.js` | Adicionou `"classification"` ao array `backendUploadProjectTypes` |
| `uploadButtonHandlerV2.js` | Condição de "annotated" passou a incluir `image.labels` |
| `imageUploadEndpoints.js` | `POSTUploadImageUI` passou a capturar e processar `req.body.labels` |
| `annotationService2.js` | `fromUIUpload` passou a montar `labels` para dataset do tipo `classification` |
| `uploadImage.test.js` | 3 novos testes de integração cobrindo multilabel, single-label e sem labels |

---

## Diferença crítica: text-image-pairs vs. classification

- **Classification**: anotação são `labels` (array de strings). O `processDroppedFiles-classification.js` popula `image.labels`.
- **Text-image-pairs**: anotação é um objeto `annotation` com `converted.textAnnotations` (array de `{prefix, suffix}`). O `processDroppedFiles-text-image-pairs.js` popula `image.annotation` via `findAnnotationForImage`.

Portanto, text-image-pairs **já usa `image.annotation`** — o mesmo campo que object-detection. Mas o `annotationService2.processAnnotationSaveRequest` trata datasets que não são `isClassification` passando pela rota de bounding boxes (`validateAnnotationBoxes`, `saveImageAnnotationHistory`, etc.), o que é incorreto para text-image-pairs.

No backend, `annotationService2` já tem um hook parcial:
```javascript
// Skip thumbnail generation for text-image-pairs (no visual annotation)
if (aRequest.dataset.type !== "text-image-pairs") {
    promises.push(timer.time(pubGenerateAnnotationThumb)(aRequest));
}
```
Mas ainda chama `saveImageAnnotationHistory` e `validateAnnotationBoxes` para text-image-pairs.

---

## O que o `image.annotation` carrega para text-image-pairs

O `findAnnotationForImage` retorna o objeto de anotação parseado do arquivo JSONL/XML. Para text-image-pairs, a estrutura `converted` contém:
```json
{
  "textAnnotations": [
    { "prefix": "Qual pergunta?", "suffix": "Resposta" }
  ]
}
```

Quando este `annotation` é enviado via `datasetsApi.saveImageWithAnnotations`, o campo `annotation` chega no `POSTUploadImageUI` e é passado para `annotationService2.saveAnnotationFromUIUpload`.

O `updateSourceAnnotations` no `annotationService2` para non-classification chama `validateAnnotationBoxes(annotation)` — que irá falhar ou retornar bad annotations para uma annotation sem `boxes`.

---

## Plano de implementação

### Arquivo 1: `app/src/scripts/routes/uploadFunctionality.js`

Adicionar `"text-image-pairs"` ao array `backendUploadProjectTypes`:

```javascript
const backendUploadProjectTypes = [
    "object-detection",
    "instance-segmentation",
    "semantic-segmentation",
    "keypoint-detection",
    "classification",
    "text-image-pairs"   // ← ADICIONAR
];
```

### Arquivo 2: `app/src/scripts/routes/uploadButtonHandlerV2.js`

Adicionar condição de "annotated" para text-image-pairs (imagem com annotation que tem textAnnotations):

```javascript
if (image.annotation || (image.labels && image.labels[0] != "Unlabeled")) {
    totalAnnotated++;
```

Passar a ser:

```javascript
if (
    (image.annotation && image.annotation !== "Unlabeled") ||
    (image.labels && image.labels[0] != "Unlabeled")
) {
    totalAnnotated++;
```

Na verdade, como text-image-pairs já popula `image.annotation`, a condição atual já conta como annotated. **Este arquivo provavelmente não precisa de mudança.** A confirmar durante a implementação.

### Arquivo 3: `app/functions/services/imageUpload/imageUploadEndpoints.js`

Já foi modificado (estado atual da master) para processar `req.body.labels`. Para text-image-pairs, `annotation` já é passado. **Sem mudança necessária aqui** — o endpoint já captura `annotation` e chama `saveAnnotationFromUIUpload`.

### Arquivo 4: `app/functions/services/annotation/annotationService2.js`

Este é o arquivo mais crítico. Há dois lugares para mexer:

#### 4a. `processAnnotationSaveRequest` — pular steps indevidos para text-image-pairs

```javascript
const promises = [timer.time(executeSaveOperations)(aggregator)];
if (!aRequest.isClassification) {
    promises.push(timer.time(saveImageAnnotationHistory)(aRequest));
    // Skip thumbnail generation for text-image-pairs (no visual annotation)
    if (aRequest.dataset.type !== "text-image-pairs") {
        promises.push(timer.time(pubGenerateAnnotationThumb)(aRequest));
    }
}
```

Passar a ser:

```javascript
const promises = [timer.time(executeSaveOperations)(aggregator)];
const isTextImagePairs = aRequest.dataset.type === "text-image-pairs";
if (!aRequest.isClassification && !isTextImagePairs) {
    promises.push(timer.time(saveImageAnnotationHistory)(aRequest));
    promises.push(timer.time(pubGenerateAnnotationThumb)(aRequest));
}
```

(Remove a condição de thumbnail que já estava lá e unifica a lógica.)

#### 4b. `updateSourceAnnotations` — guardar textAnnotations corretamente

```javascript
function updateSourceAnnotations(aRequest, aggregator) {
    if (aRequest.isClassification) {
        // ... labels path
    } else {
        const { annotation, annotationGroup, agent, dataset } = aRequest;
        const badAnnotations = validator.validateAnnotationBoxes(annotation);  // ← problemático para text-image-pairs
        ...
    }
}
```

Passar a ser:

```javascript
function updateSourceAnnotations(aRequest, aggregator) {
    if (aRequest.isClassification) {
        // ... labels path (inalterado)
    } else if (aRequest.dataset.type === "text-image-pairs") {
        const { annotation, annotationGroup } = aRequest;
        const sourceId = aRequest.source.id;
        // Salva diretamente o objeto converted com textAnnotations
        const annotationToSave = _computeAnnotationToSave(annotation, aRequest.dataset);
        annotationToSave.lastSet = aRequest.now;
        if (aRequest.agent) annotationToSave.by = aRequest.agent;
        aggregator.sources.updateAnnotation(sourceId, annotationGroup, annotationToSave);
        aRequest.savedAnnotation = annotationToSave;
        return [];  // sem bad annotations
    } else {
        // ... object-detection path (inalterado)
    }
}
```

#### 4c. `fromUIUpload` — não precisa de mudança

text-image-pairs já passa `annotation` (não `labels`), e `fromUIUpload` já repassa `annotation` para o `AnnotationSaveRequest`. O `isClassification` será `false`, então o flow correto será seguido com as correções acima.

### Arquivo 5: `app/functions/test/imageUpload/uploadImage.test.js`

Adicionar testes de integração para text-image-pairs, seguindo o mesmo padrão dos testes de classification adicionados no PR #10048:

1. **UI upload com annotation text-image-pairs** — envia `annotation` com `converted.textAnnotations`, verifica que `source.annotations[group].converted` contém `textAnnotations` correto e status `annotated`
2. **UI upload sem annotation** — envia imagem sem annotation, verifica status `unannotated`

---

## Resumo dos arquivos a modificar

| Arquivo | Mudança |
|---|---|
| `app/src/scripts/routes/uploadFunctionality.js` | +1 linha: `"text-image-pairs"` no array |
| `app/functions/services/annotation/annotationService2.js` | `updateSourceAnnotations` + `processAnnotationSaveRequest` para tratar text-image-pairs corretamente |
| `app/functions/test/imageUpload/uploadImage.test.js` | 2 novos testes de integração |

`uploadButtonHandlerV2.js` e `imageUploadEndpoints.js` provavelmente não precisam de mudança (a confirmar).

---

## Ordem de execução

1. Backend: `annotationService2.js`
2. Frontend: `uploadFunctionality.js`
3. Testes: `uploadImage.test.js`
4. Rodar `npm run test:unit` e `npm run test:emulators` no `/app`
