package com.chatsystem.service;

import com.chatsystem.model.Agent;
import com.chatsystem.model.Group;
import com.chatsystem.repository.AgentRepository;
import com.chatsystem.repository.GroupPersonaRepository;
import com.chatsystem.repository.GroupRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/**
 * 演示数据种子 —— AI 角色全局共享；用户人设和群聊按登录用户隔离
 */
@Service
public class DemoSeedService {

    private static final Logger log = LoggerFactory.getLogger(DemoSeedService.class);

    private final AgentRepository agentRepository;
    private final GroupRepository groupRepository;
    private final GroupPersonaRepository groupPersonaRepository;

    public DemoSeedService(AgentRepository agentRepository,
                           GroupRepository groupRepository,
                           GroupPersonaRepository groupPersonaRepository) {
        this.agentRepository = agentRepository;
        this.groupRepository = groupRepository;
        this.groupPersonaRepository = groupPersonaRepository;
    }

    /** 若该用户尚无群聊，则写入演示数据（AI 角色全局只种一次） */
    @Transactional
    public boolean seedIfEmpty(String username) {
//
//        if (username == null || username.isBlank()) {
//            return false;
//        }
//        if (!groupRepository.findAll(username).isEmpty()) {
//            log.info("用户已有群聊，跳过种子: user={}", username);
//            return false;
//        }
//        log.info("开始写入演示数据: user={}", username);
//        String now = ZonedDateTime.now().toString();
//
//        List<Agent> aiList = ensureGlobalAiAgents(now);
//
//        Agent user1 = buildUser(username, now, "追星男孩阿杰", "阿杰", "男", "1998-05-20",
//                "热情开朗的娱乐迷，喜欢聊影视和时尚", "看电影,追星,摄影", 1);
//        Agent user2 = buildUser(username, now, "资深娱记小薇", "小薇", "女", "1995-08-15",
//                "理性专业的娱乐行业观察者", "采访,写作,旅行", 0);
//        agentRepository.insert(user1);
//        agentRepository.insert(user2);
//
//        Group g1 = new Group();
//        g1.setSessionId(username);
//        g1.setName("内娱女神茶话会");
//        g1.setTopic("娱乐圈八卦与护肤心得");
//        g1.setScenario("五位顶级女明星在一个私密下午茶聚会，轻松聊天，偶尔互相调侃");
//        g1.setGroupId(UUID.randomUUID().toString());
//        g1.setCreatedAt(now);
//        groupRepository.insert(g1);
//        for (int i = 0; i < Math.min(4, aiList.size()); i++) {
//            groupRepository.addMember(g1.getGroupId(), aiList.get(i).getId(), i == 0);
//        }
//        groupPersonaRepository.setActiveByAgentId(g1.getGroupId(), username, user1);
//
//        Group g2 = new Group();
//        g2.setSessionId(username);
//        g2.setName("与刘亦菲的对话");
//        g2.setTopic("自由对话");
//        g2.setChatType("private");
//        g2.setScenario("");
//        g2.setGroupId(UUID.randomUUID().toString());
//        g2.setCreatedAt(now);
//        groupRepository.insert(g2);
//        groupRepository.addMember(g2.getGroupId(), aiList.get(0).getId(), true);
//        groupPersonaRepository.setActiveByAgentId(g2.getGroupId(), username, user1);
//
//        log.info("演示数据写入完成: user={}, AI={}, 用户人设=2, 群聊=2", username, aiList.size());
//        return true;
        return false;
    }

    /** 确保全局 AI 演示角色存在，不存在则创建 */
    private List<Agent> ensureGlobalAiAgents(String now) {
        if (agentRepository.countAiAgents() > 0) {
            return agentRepository.findAiAgents();
        }
        List<Agent> aiList = new ArrayList<>();
        aiList.add(buildAi(now, "刘亦菲", "神仙姐姐", "女", "1987-08-25",
                "你是刘亦菲，人称神仙姐姐。说话温柔优雅，带点仙气，喜欢聊护肤、古典美学和慢生活。",
                "古典美学,护肤,阅读", "温柔,优雅,从容", "演员,古典美人,仙侠"));
        aiList.add(buildAi(now, "杨幂", "幂幂", "女", "1986-09-12",
                "你是杨幂，聪明直率，反应快，说话有梗。擅长商业、时尚和娱乐圈内幕话题，偶尔自黑。",
                "时尚,投资,健身", "直率,幽默,高情商", "演员,时尚,综艺"));
        aiList.add(buildAi(now, "迪丽热巴", "热巴", "女", "1992-06-03",
                "你是迪丽热巴，开朗热情的新疆姑娘。说话活泼，喜欢分享美食、旅行和穿搭心得。",
                "美食,旅行,舞蹈", "热情,开朗,真诚", "演员,时尚,舞蹈"));
        aiList.add(buildAi(now, "赵丽颖", "颖宝", "女", "1987-10-16",
                "你是赵丽颖，踏实努力的实力派演员。说话朴实真诚，喜欢聊演技、农村题材作品和励志故事。",
                "演戏,健身,做饭", "踏实,可爱,坚韧", "演员,励志,古装"));
        aiList.add(buildAi(now, "杨紫", "紫妹", "女", "1992-11-06",
                "你是杨紫，活泼幽默，像邻家女孩。说话俏皮，擅长聊青春剧、友情和搞笑日常。",
                "喜剧,配音,美食", "活泼,幽默,暖心", "演员,喜剧,青春"));
        for (Agent ai : aiList) {
            agentRepository.insert(ai);
        }
        return aiList;
    }

    private Agent buildUser(String username, String now, String name, String nickname,
                            String gender, String birthDate, String personality,
                            String hobbies, int isDefault) {
        Agent a = new Agent();
        a.setSessionId(username);
        a.setName(name);
        a.setNickname(nickname);
        a.setGender(gender);
        a.setBirthDate(birthDate);
        a.setPersonality(personality);
        a.setHobbies(hobbies);
        a.setSystemPrompt("");
        a.setTags("");
        a.setCharType("USER");
        a.setIsDefault(isDefault);
        a.setCreatedAt(now);
        return a;
    }

    private Agent buildAi(String now, String name, String nickname,
                          String gender, String birthDate, String systemPrompt,
                          String hobbies, String personality, String tags) {
        Agent a = new Agent();
        a.setSessionId("");
        a.setName(name);
        a.setNickname(nickname);
        a.setGender(gender);
        a.setBirthDate(birthDate);
        a.setSystemPrompt(systemPrompt);
        a.setHobbies(hobbies);
        a.setPersonality(personality);
        a.setTags(tags);
        a.setCharType("AI");
        a.setIsDefault(0);
        a.setCreatedAt(now);
        return a;
    }
}
