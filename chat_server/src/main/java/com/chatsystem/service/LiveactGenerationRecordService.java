package com.chatsystem.service;

import com.chatsystem.model.LiveactGenerationRecord;
import com.chatsystem.repository.LiveactGenerationRecordRepository;
import com.chatsystem.repository.DigitalHumanRepository;
import com.chatsystem.model.DigitalHuman;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

/**
 * LiveAct 生成记录管理服务
 */
@Service
public class LiveactGenerationRecordService {

    private static final Logger log = LoggerFactory.getLogger(LiveactGenerationRecordService.class);
    private final LiveactGenerationRecordRepository repository;
    private final DigitalHumanRepository dhRepository;

    public LiveactGenerationRecordService(LiveactGenerationRecordRepository repository,
                                           DigitalHumanRepository dhRepository) {
        this.repository = repository;
        this.dhRepository = dhRepository;
    }

    /** 创建生成记录 */
    public LiveactGenerationRecord create(LiveactGenerationRecord rec) {
        return repository.insert(rec);
    }

    /** 某数字人的所有生成记录（需验证所有权） */
    public List<LiveactGenerationRecord> listByDhId(String dhId, String username) {
        DigitalHuman dh = dhRepository.findById(dhId)
                .orElseThrow(() -> new IllegalArgumentException("数字人不存在"));
        if (!dh.getUsername().equals(username)) {
            throw new IllegalArgumentException("无权访问此数字人的生成记录");
        }
        return repository.findByDhId(dhId, username);
    }

    /** 当前用户的所有生成记录 */
    public List<LiveactGenerationRecord> listByUser(String username) {
        return repository.findByUsername(username);
    }

    /** 更新名称 */
    public void updateName(Long id, String username, String recordName) {
        LiveactGenerationRecord rec = repository.findById(id, username)
                .orElseThrow(() -> new IllegalArgumentException("记录不存在"));
        repository.updateName(id, recordName);
    }

    /** 删除记录（含 MinIO 文件清理，由调用方负责） */
    public int delete(Long id, String username) {
        return repository.delete(id, username);
    }

    /** 按 ID 查询 */
    public LiveactGenerationRecord getById(Long id, String username) {
        return repository.findById(id, username)
                .orElseThrow(() -> new IllegalArgumentException("生成记录不存在"));
    }
}
