package com.campus.market.config;

import cn.hutool.crypto.digest.BCrypt;
import com.campus.market.entity.User;
import com.campus.market.service.UserService;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.boot.DefaultApplicationArguments;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class AdminBootstrapRunnerTest {

    @Test
    void skipsWhenInitialPasswordIsBlank() {
        AdminBootstrapProperties props = new AdminBootstrapProperties();
        props.setUsername("admin");
        props.setInitialPassword("   ");
        UserService userService = mock(UserService.class);

        new AdminBootstrapRunner(props, userService).run(new DefaultApplicationArguments());

        verify(userService, never()).save(any());
    }

    @Test
    void skipsWhenAdminAlreadyExists() {
        AdminBootstrapProperties props = new AdminBootstrapProperties();
        props.setUsername("admin");
        props.setInitialPassword("StrongPass!2026");
        UserService userService = mock(UserService.class);
        User existing = new User();
        existing.setUsername("admin");
        when(userService.findByUsername("admin")).thenReturn(existing);

        new AdminBootstrapRunner(props, userService).run(new DefaultApplicationArguments());

        verify(userService, never()).save(any());
    }

    @Test
    void createsAdminWithBcryptPasswordWhenMissing() {
        AdminBootstrapProperties props = new AdminBootstrapProperties();
        props.setUsername("admin");
        props.setInitialPassword("StrongPass!2026");
        UserService userService = mock(UserService.class);
        when(userService.findByUsername("admin")).thenReturn(null);

        new AdminBootstrapRunner(props, userService).run(new DefaultApplicationArguments());

        ArgumentCaptor<User> captor = ArgumentCaptor.forClass(User.class);
        verify(userService).save(captor.capture());
        User saved = captor.getValue();
        assertEquals("admin", saved.getUsername());
        assertEquals("ADMIN", saved.getRole());
        assertEquals(0, saved.getStatus());
        assertTrue(BCrypt.checkpw("StrongPass!2026", saved.getPassword()));
    }
}
