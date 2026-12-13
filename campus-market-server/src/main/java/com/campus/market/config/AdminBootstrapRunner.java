package com.campus.market.config;

import cn.hutool.crypto.digest.BCrypt;
import com.campus.market.entity.User;
import com.campus.market.service.UserService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;

@Slf4j
@Component
@RequiredArgsConstructor
public class AdminBootstrapRunner implements ApplicationRunner {

    private final AdminBootstrapProperties properties;
    private final UserService userService;

    @Override
    public void run(ApplicationArguments args) {
        String username = properties.getUsername() == null ? "" : properties.getUsername().trim();
        String initialPassword = properties.getInitialPassword();

        if (!StringUtils.hasText(username) || !StringUtils.hasText(initialPassword)) {
            log.info("ADMIN_INITIAL_PASSWORD is not configured; skipping default admin bootstrap.");
            return;
        }

        if (userService.findByUsername(username) != null) {
            return;
        }

        User admin = new User();
        admin.setUsername(username);
        admin.setPassword(BCrypt.hashpw(initialPassword));
        admin.setNickname(StringUtils.hasText(properties.getNickname()) ? properties.getNickname() : username);
        admin.setRole("ADMIN");
        admin.setStatus(0);
        userService.save(admin);
        log.info("Bootstrapped initial administrator account '{}'.", username);
    }
}
