package com.kaditsm.auth.config.security;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import com.kaditsm.auth.application.port.out.TokenBlacklistPort;
import com.kaditsm.auth.application.port.out.TokenParserPort;

import java.io.IOException;
import java.util.Collections;

@Component
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private final TokenParserPort tokenParserPort;
    private final TokenBlacklistPort blacklist;

    public JwtAuthenticationFilter(TokenParserPort tokenParserPort, TokenBlacklistPort blacklist) {
        this.blacklist = blacklist;
        this.tokenParserPort = tokenParserPort;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain) throws ServletException, IOException {

        String authHeader = request.getHeader("Authorization");

        if (authHeader != null && authHeader.startsWith("Bearer ")) {
            String token = authHeader.substring(7);

            tokenParserPort.parseAccessToken(token)
                    .filter(access -> !blacklist.isBlacklisted(access.id()))
                    .ifPresent(access -> SecurityContextHolder.getContext().setAuthentication(
                            new UsernamePasswordAuthenticationToken(access, null, Collections.emptyList())));
        }

        filterChain.doFilter(request, response);
    }
}
