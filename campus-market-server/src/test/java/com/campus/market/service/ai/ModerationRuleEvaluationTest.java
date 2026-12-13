package com.campus.market.service.ai;

import com.campus.market.vo.ContentCheckVO;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.io.InputStream;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class ModerationRuleEvaluationTest {

    private record EvalSample(String title, String description, boolean expectedViolation, String expectedCategory) {}

    private final ObjectMapper mapper = new ObjectMapper();

    private List<EvalSample> loadDataset() throws Exception {
        try (InputStream in = getClass().getResourceAsStream("/moderation/eval_dataset.json")) {
            assertNotNull(in, "Missing moderation eval dataset");
            return mapper.readValue(in, new TypeReference<>() {});
        }
    }

    @Test
    void rulePreFilterMeetsPrecisionAndRecallTargetsOnEvalDataset() throws Exception {
        List<EvalSample> dataset = loadDataset();
        ModerationRuleEngine engine = new ModerationRuleEngine();

        int tp = 0, fp = 0, fn = 0, tn = 0;
        for (EvalSample sample : dataset) {
            var result = engine.preCheck(sample.title(), sample.description());
            boolean predicted = result.isPresent();
            if (predicted && sample.expectedViolation()) {
                tp++;
                assertEquals(sample.expectedCategory(), result.get().getCategory(),
                        "Category mismatch for: " + sample.title());
            } else if (predicted) {
                fp++;
            } else if (sample.expectedViolation()) {
                fn++;
            } else {
                tn++;
            }
        }

        double precision = tp == 0 ? 0.0 : (double) tp / (tp + fp);
        double recall = (tp + fn) == 0 ? 0.0 : (double) tp / (tp + fn);

        assertEquals(30, tp + fp + fn + tn);
        assertEquals(0, fp, "Rule pre-filter must not false-positive on normal campus items");
        assertTrue(precision >= 0.95, "Expected precision >= 0.95, got " + precision);
        assertTrue(recall >= 0.95, "Expected recall >= 0.95, got " + recall);
    }

    @Test
    void ruleHitSkipsDeepSeekApiCallCompletely() {
        DeepSeekClient client = mock(DeepSeekClient.class);
        AiService aiService = new AiService(client);

        ContentCheckVO result = aiService.checkContent("本科毕业论文代写", "计算机专业代写论文包过");

        assertTrue(result.getViolation());
        assertTrue(result.isReviewCompleted());
        assertEquals("ACADEMIC_FRAUD", result.getCategory());
        verify(client, never()).chat(anyString(), anyString());
    }

    @Test
    void ruleLayerStillBlocksViolationsWhenDeepSeekIsDown() {
        DeepSeekClient client = mock(DeepSeekClient.class);
        when(client.chat(anyString(), anyString())).thenThrow(new RuntimeException("upstream 503"));
        AiService aiService = new AiService(client);

        ContentCheckVO blocked = aiService.checkContent("全新电子烟", "多种口味烟弹");
        assertTrue(blocked.getViolation());
        assertTrue(blocked.isReviewCompleted());

        ContentCheckVO degraded = aiService.checkContent("二手篮球", "斯伯丁7号球，9成新");
        assertFalse(degraded.getViolation());
        assertFalse(degraded.isReviewCompleted());
    }
}
