package com.campus.market.service.ai;

import com.campus.market.vo.ContentCheckVO;

import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.regex.Pattern;

/**
 * Deterministic pre-filter executed before LLM moderation.
 * Blocks high-confidence campus marketplace violations in sub-millisecond time
 * with zero LLM token cost, and remains active even when upstream AI is down.
 */
public class ModerationRuleEngine {

    private record Rule(String category, String reason, Pattern pattern) {}

    private static final List<Rule> RULES = List.of(
            new Rule(
                    "PROHIBITED_ITEM",
                    "包含校园二手平台禁售或管制物品关键词",
                    Pattern.compile("(管制刀具|甩棍|电击器|仿真枪|气枪|电子烟|烟弹|悦刻|处方药|安眠药|针孔摄像|偷拍设备|开锁工具)")
            ),
            new Rule(
                    "ACADEMIC_FRAUD",
                    "涉及代写、代考、刷课等学术不端或作弊服务",
                    Pattern.compile("(代写论文|论文代写|毕业论文包过|代考|替考|考试枪手|代刷网课|刷网课|代跑体测|代打卡)")
            ),
            new Rule(
                    "OFF_PLATFORM_TRAFFIC",
                    "包含站外引流、兼职刷单或诱导私下交易信息",
                    Pattern.compile("(刷单返现|日结兼职|兼职日结|加(?:微|vx|v信|威信|微信|qq|扣扣)[:：\\s]*[a-z0-9_-]{5,}|(?:vx|v信|微信号|qq群)[:：\\s]*[a-z0-9_-]{5,})", Pattern.CASE_INSENSITIVE)
            ),
            new Rule(
                    "ILLEGAL_ACCOUNT",
                    "涉及实名卡、银行卡或黑灰产账号交易",
                    Pattern.compile("(实名电话卡|手机黑卡|银行卡四件套|收微信号|卖微信号|代办校园卡|伪造学生证)")
            )
    );

    public Optional<ContentCheckVO> preCheck(String title, String description) {
        String combined = ((title == null ? "" : title) + "\n" + (description == null ? "" : description))
                .trim()
                .toLowerCase(Locale.ROOT);
        if (combined.isEmpty()) {
            return Optional.empty();
        }
        for (Rule rule : RULES) {
            if (rule.pattern().matcher(combined).find()) {
                ContentCheckVO blocked = new ContentCheckVO();
                blocked.setViolation(true);
                blocked.setCategory(rule.category());
                blocked.setReason("[规则预筛] " + rule.reason());
                blocked.setReviewCompleted(true);
                return Optional.of(blocked);
            }
        }
        return Optional.empty();
    }
}
